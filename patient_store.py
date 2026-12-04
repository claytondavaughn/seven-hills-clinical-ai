"""Synthetic-only, per-user patient persistence. No scans or client-owned keys."""
import os, json, re, hashlib
from datetime import datetime, timezone, date
from decimal import Decimal
import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

class Invalid(ValueError): pass
class Missing(ValueError): pass
class Conflict(ValueError): pass

def now():
    return datetime.now(timezone.utc).isoformat()

def clean_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}',value):
        raise Invalid('Invalid identifier')
    return value

def safe_json(value):
    return json.loads(json.dumps(value, default=lambda x: float(x) if isinstance(x,Decimal) else str(x)))

def bounded(value, limit=30000):
    if not isinstance(value,dict) or len(json.dumps(value,default=str))>limit:
        raise Invalid('Invalid record')
    try: return json.loads(json.dumps(value,allow_nan=False),parse_float=Decimal)
    except (TypeError,ValueError): raise Invalid('Invalid JSON record')

def metrics(value):
    if not isinstance(value,dict): raise Invalid('Invalid metrics')
    out={}
    for k,lo,hi in [('pps',0,100),('weight_lb',0.01,1500),('mac_cm',0.01,150),('adl_dependence',0,6)]:
        if k not in value or value[k] in ('',None): continue
        v=value[k]
        if isinstance(v,bool) or not isinstance(v,(int,float,Decimal)) or not Decimal(str(v)).is_finite() or not lo<=v<=hi: raise Invalid('Invalid '+k)
        if k=='pps' and v%10: raise Invalid('PPS must be in increments of ten')
        if k=='adl_dependence' and v%1: raise Invalid('ADL count must be an integer')
        out[k]=Decimal(str(v))
    for k,allowed in [('fast',['1','2','3','4','5','6A','6B','6C','6D','6E','7A','7B','7C','7D','7E','7F']),('nyha',['I','II','III','IV'])]:
        if value.get(k) in ('',None): continue
        if value[k] not in allowed: raise Invalid('Invalid '+k)
        out[k]=value[k]
    return out

def history_order(row):
    return (row['assessment_date'],row.get('finalized_at',row['created_at']),row['visit_id'])

def history_fingerprint(rows):
    return hashlib.sha256(json.dumps(sorted((x['visit_id'],int(x['version'])) for x in rows)).encode()).hexdigest()

def compare(current, previous):
    result={}
    for k,v in current.items():
        if k not in previous: continue
        old=previous[k]
        result[k]={'previous':old,'current':v,'changed':v!=old}
        if k in ('pps','weight_lb','mac_cm','adl_dependence'):
            result[k]['delta']=v-old
            if k=='weight_lb' and old>0: result[k]['percent']=round((v-old)/old*100,2)
    return result

class Store:
    def __init__(self, sub, table=None, client=None):
        self.sub=clean_id(sub)
        self.pk='USER#'+self.sub
        self.client=client
        self.table=table if table is not None else boto3.resource('dynamodb').Table(os.environ['CLINICAL_TABLE_NAME'])
    def key(self,sk): return {'PK':self.pk,'SK':sk}
    def get(self,sk):
        row=self.table.get_item(Key=self.key(sk),ConsistentRead=True).get('Item')
        if not row: raise Missing('Record not found')
        return row
    def put(self,sk,data,version=None):
        row={**data,**self.key(sk),'updated_at':now(),'updated_by':self.sub}
        args={'Item':row}
        if version is None: args['ConditionExpression']='attribute_not_exists(PK)'
        else:
            args.update(ConditionExpression='#v = :v AND #s = :draft',ExpressionAttributeNames={'#v':'version','#s':'status'},ExpressionAttributeValues={':v':version,':draft':'draft'})
        try: self.table.put_item(**args)
        except ClientError as e:
            if e.response['Error']['Code']=='ConditionalCheckFailedException': raise Conflict('Record already exists or version changed')
            raise
        return row
    def finalize(self, profile, previous, sk, row):
        # Atomically prevent another finalization or closure between history check and write.
        stamp=now()
        row={**row,**self.key(sk),'updated_at':stamp,'updated_by':self.sub}
        serializer=TypeSerializer()
        def av(values): return {k:serializer.serialize(v) for k,v in values.items()}
        table=self.table.name
        revision=int(profile.get('chart_revision',0))+1
        try:
            (self.client if self.client is not None else boto3.client('dynamodb')).transact_write_items(TransactItems=[
                {'Update':{'TableName':table,'Key':av(self.key(profile['SK'])),
                    'UpdateExpression':'SET updated_at = :now, updated_by = :actor, chart_revision = :rev',
                    'ConditionExpression':'updated_at = :old AND #s = :status',
                    'ExpressionAttributeNames':{'#s':'status'},
                    'ExpressionAttributeValues':av({':now':stamp,':actor':self.sub,':rev':revision,':old':profile['updated_at'],':status':profile['status']})}},
                {'Put':{'TableName':table,'Item':av(row),
                    'ConditionExpression':'#v = :v AND #s = :draft',
                    'ExpressionAttributeNames':{'#v':'version','#s':'status'},
                    'ExpressionAttributeValues':av({':v':previous['version'],':draft':'draft'})}},
            ])
        except ClientError as e:
            code=e.response['Error']['Code']
            reasons=e.response.get('CancellationReasons',[])
            if code=='TransactionConflictException' or (code=='TransactionCanceledException' and any(x.get('Code') in ('ConditionalCheckFailed','TransactionConflict') for x in reasons)):
                raise Conflict('The chart or draft changed; review again')
            raise
        return row
    def query(self,prefix):
        args={'KeyConditionExpression':Key('PK').eq(self.pk)&Key('SK').begins_with(prefix),'ConsistentRead':True,'Limit':100}
        while True:
            page=self.table.query(**args)
            yield from page.get('Items',[])
            if not page.get('LastEvaluatedKey'): break
            args['ExclusiveStartKey']=page['LastEvaluatedKey']
    def prognosis(self, pid, visits):
        clinical=[v for v in visits if v['visit_type'] in ('Admission','Routine nursing visit','PRN visit','Recertification','Face-to-face')]
        latest=clinical[-1] if clinical else None
        flagged=next((v for v in reversed(clinical) if v.get('prognosis_observation') in ('change','concern','no_concern')),None)
        if flagged and flagged.get('prognosis_observation')=='no_concern': flagged=None
        signals=[]
        if latest:
            for metric in ('pps','weight_lb','mac_cm','adl_dependence','fast','nyha'):
                if metric not in latest['metrics']: continue
                prior=next((v for v in reversed(clinical[:-1]) if v['assessment_date']<latest['assessment_date'] and metric in v['metrics']),None)
                if prior:
                    signals.append({'metric':metric,'previous_date':prior['assessment_date'],'current_date':latest['assessment_date'],
                                    **compare({metric:latest['metrics'][metric]},prior['metrics'])[metric]})
        review=None
        if flagged:
            try: review=self.get('PROGNOSIS#'+pid+'#'+flagged['visit_id'])
            except Missing: pass
        return {'latest_date':latest['assessment_date'] if latest else None,'signals':signals,'review':review,
                'observation':{k:flagged[k] for k in ('visit_id','assessment_date','prognosis_observation','prognosis_reason')} if flagged else None}
    def benefit_plan(self,pid,body):
        n=body.get('period')
        if type(n) is not int or not 1<=n<=100: raise Invalid('Enter a benefit period from 1 to 100')
        try: start=date.fromisoformat(body['start']).isoformat();end=date.fromisoformat(body['end']).isoformat()
        except (KeyError,ValueError,TypeError): raise Invalid('Enter valid benefit period dates')
        if start>end: raise Invalid('Benefit period end cannot precede start')
        note=body.get('note','')
        if not isinstance(note,str) or len(note)>500: raise Invalid('Benefit period note is too long')
        # Keep each recorded version and identify its target period; no inferred Medicare dates.
        change=clean_id(body.get('change_id'))
        return self.put('BENEFIT#'+pid+'#'+change,{'patient_id':pid,'period':n,'start':start,'end':end,
            'note':note.strip(),'created_at':now(),'created_by':self.sub})
    def coverage(self,pid,visits):
        clinical=[v for v in visits if v['visit_type'] in ('Admission','Routine nursing visit','PRN visit','Recertification')]
        days={v['assessment_date'] for v in clinical}
        plans=sorted(self.query('COVERAGE#'+pid+'#'),key=lambda x:x['from_date'])
        return [{**p,'documented_days':sum(p['from_date']<=day<=p['through_date'] for day in days)} for p in plans]
    def coverage_plan(self,pid,body):
        try: start=date.fromisoformat(body['from_date']);end=date.fromisoformat(body['through_date'])
        except (KeyError,ValueError,TypeError): raise Invalid('Enter valid dates for the coverage target')
        if not 0<=(end-start).days<=90: raise Invalid('Coverage windows must run 1–91 days')
        target=body.get('target_days')
        if type(target) is not int or not 1<=target<=(end-start).days+1: raise Invalid('Target must fit the number of calendar days in the window')
        return self.put('COVERAGE#'+pid+'#'+clean_id(body.get('plan_id')),
            {'patient_id':pid,'from_date':start.isoformat(),'through_date':end.isoformat(),'target_days':target,'created_at':now(),'created_by':self.sub})
    def work_item(self, pid, body):
        work_id=clean_id(body.get('work_id'))
        sk='WORK#'+pid+'#'+work_id
        if body.get('action')=='complete_work':
            old=self.get(sk)
            if old['status']=='complete': return old
            return self.put(sk,{**old,'status':'complete','version':2,'completed_at':now(),'completed_by':self.sub},1)
        category=body.get('category')
        if category not in ('IDG','Recertification','Face-to-face','CTI evidence summary','Visit coverage','Documentation review'):
            raise Invalid('Invalid work category')
        try: due=date.fromisoformat(body['due_date']).isoformat()
        except (KeyError,ValueError,TypeError): raise Invalid('Enter a valid team target date')
        note=body.get('note','')
        if not isinstance(note,str) or len(note)>500: raise Invalid('Work item note is too long')
        return self.put(sk,{'patient_id':pid,'work_id':work_id,'category':category,'due_date':due,
                            'note':note.strip(),'status':'draft','version':1,'created_at':now(),'created_by':self.sub})
    def dispatch(self,body,review):
        action=body.get('action')
        if action=='command_center':
            profiles=list(self.query('PROFILE#'))
            rows=[]
            for p in profiles:
                visits=[v for v in self.query('VISIT#'+p['patient_id']+'#') if v['status']=='final']
                visits.sort(key=history_order)
                rows.append({'patient_id':p['patient_id'],'name':p['profile']['name'],'diagnosis':p['profile']['diagnosis'],'status':p['status'],'last_visit':visits[-1]['assessment_date'] if visits else None,'benefit_period':visits[-1]['benefit_period'] if visits else None,'visit_count':len(visits),'last_idg':next((v['assessment_date'] for v in reversed(visits) if v['visit_type']=='IDG'),None),'last_f2f':next((v['assessment_date'] for v in reversed(visits) if v['visit_type']=='Face-to-face'),None),'location':p['profile'].get('location',''),'clinician':p['profile'].get('clinician',''),'coverage':self.coverage(p['patient_id'],visits),'trajectory':[{'date':v['assessment_date'],'metrics':v['metrics']} for v in visits if v['metrics']][-12:],'prognosis':self.prognosis(p['patient_id'],visits)})
            return {'patients':rows,'work_items':list(self.query('WORK#')),'regulatory_metrics_enabled':False}
        if action=='list_patients':
            return {'patients':list(self.query('PROFILE#'))}
        pid=clean_id(body.get('patient_id'))
        profile_key='PROFILE#'+pid
        if action=='create_patient':
            p=bounded(body.get('profile'))
            if not all(isinstance(p.get(k),str) and p[k].strip() for k in ('name','diagnosis','sex')): raise Invalid('Missing profile fields')
            if type(p.get('age')) is not int or not 0<=p['age']<=120: raise Invalid('Invalid age')
            if not isinstance(p.get('comorbidities'),list) or not all(isinstance(x,str) and x.strip() for x in p['comorbidities']): raise Invalid('Invalid comorbidities')
            p={k:p[k] for k in ('name','diagnosis','sex','age','comorbidities','location','clinician') if k in p}
            for k in ('location','clinician'):
                if k in p and (not isinstance(p[k],str) or len(p[k])>80): raise Invalid('Invalid '+k)
                if k in p: p[k]=p[k].strip()
            return {'patient':self.put(profile_key,{'patient_id':pid,'profile':p,'created_at':now(),'created_by':self.sub,'status':'active'})}
        profile=self.get(profile_key)
        if action in ('save_benefit_plan','save_coverage_plan'):
            if profile['status'] in ('discharged','deceased'): raise Conflict('Patient chart is closed')
            plan=self.benefit_plan(pid,body) if action=='save_benefit_plan' else self.coverage_plan(pid,body)
            return {'plan':plan}
        if action in ('schedule_work','complete_work'):
            if action=='schedule_work' and profile['status'] in ('discharged','deceased'): raise Conflict('Cannot schedule work for a closed patient')
            return {'work_item':self.work_item(pid,body)}
        if action=='set_patient_status':
            status=body.get('status')
            if status not in ('active','inactive','discharged','deceased'): raise Invalid('Invalid patient status')
            if profile['status'] in ('discharged','deceased') and status!=profile['status']: raise Conflict('Closed patient status requires a future audited reopening workflow')
            if status==profile['status']: return {'patient':profile}
            if status in ('discharged','deceased'):
                reason=body.get('reason')
                if not isinstance(reason,str) or not reason.strip() or len(reason)>1000: raise Invalid('Closure reason required')
                if status=='discharged' and not any(v['status']=='final' and v['visit_type']=='Discharge' for v in self.query('VISIT#'+pid+'#')): raise Conflict('Finalize discharge documentation first')
                clean_id(body.get('event_id'))
            # Atomic profile replacement preserves status audit together with the transition.
            events=profile.get('status_history',[])
            if len(events)>=100: raise Conflict('Status history limit reached')
            entry={'from_status':profile['status'],'to_status':status,'reason':body.get('reason','') if status in ('discharged','deceased') else '', 'created_at':now(),'created_by':self.sub}
            row={**profile,'status':status,'status_history':events+[entry],'updated_at':now(),'updated_by':self.sub}
            try: self.table.put_item(Item=row,ConditionExpression='#s = :old AND updated_at = :at',ExpressionAttributeNames={'#s':'status'},ExpressionAttributeValues={':old':profile['status'],':at':profile['updated_at']})
            except ClientError as e:
                if e.response['Error']['Code']=='ConditionalCheckFailedException': raise Conflict('Patient status changed')
                raise
            return {'patient':row}
        prefix='VISIT#'+pid+'#'
        if action=='add_addendum':
            target=clean_id(body.get('visit_id'))
            visit=self.get(prefix+target)
            if visit['status']!='final': raise Conflict('Only finalized records accept addenda')
            note=body.get('note')
            if not isinstance(note,str) or not note.strip() or len(note)>4000: raise Invalid('Addendum text required')
            aid=clean_id(body.get('addendum_id'))
            return {'addendum':self.put('ADDENDUM#'+pid+'#'+target+'#'+aid,{'patient_id':pid,'visit_id':target,'note':note,'created_at':now(),'created_by':self.sub})}
        if action=='review_prognosis':
            if profile['status']!='active': raise Conflict('Prognosis review is for active patients')
            target=clean_id(body.get('visit_id'))
            rows=sorted((v for v in self.query(prefix) if v['status']=='final'),key=history_order)
            evidence=self.prognosis(pid,rows)
            if not evidence['observation'] or target!=evidence['observation']['visit_id']: raise Conflict('The observation changed; refresh the command center')
            decision=body.get('decision'); note=body.get('note')
            if decision not in ('confirmed','dismissed') or not isinstance(note,str) or not note.strip() or len(note)>1000:
                raise Invalid('Select a review outcome and enter a rationale')
            return {'review':self.put('PROGNOSIS#'+pid+'#'+target,{'patient_id':pid,'visit_id':target,'decision':decision,
                                'note':note.strip(),'created_at':now(),'created_by':self.sub})}
        if action=='get_chart':
            rows=list(self.query(prefix))
            final=sorted((x for x in rows if x['status']=='final'),key=history_order)
            baseline=next((x for x in final if x['visit_type']=='Admission'),None)
            return {'patient':profile,'visits':rows,'baseline':baseline,'addenda':list(self.query('ADDENDUM#'+pid+'#')),'prognosis':self.prognosis(pid,final),'coverage':self.coverage(pid,final),'benefit_plans':sorted(self.query('BENEFIT#'+pid+'#'),key=lambda row:(row['period'],row['created_at'])),'work_items':list(self.query('WORK#'+pid+'#')),'benefit_periods':sorted(set(x['benefit_period'] for x in final)),'status_history':profile.get('status_history',[])+list(self.query('STATUS#'+pid+'#'))}
        if profile['status'] in ('discharged','deceased'): raise Conflict('Patient is closed; only chart review and addenda are available')
        if action not in ('save_draft','review_visit','finalize_visit'): raise Invalid('Unknown action')
        vid=clean_id(body.get('visit_id'))
        sk=prefix+vid
        version=body.get('version',0)
        if type(version) is not int or version<0: raise Invalid('Invalid version')
        previous=self.get(sk) if version else None
        if previous and (previous['status']!='draft' or previous['version']!=version): raise Conflict('Draft changed or finalized')
        data=bounded(body.get('assessment'))
        visit_type=data.get('visit_type')
        if visit_type not in ('Admission','Routine nursing visit','PRN visit','Recertification','Discharge','IDG','Face-to-face','CTI evidence summary'): raise Invalid('Invalid visit type')
        try: day=date.fromisoformat(data['assessment_date']).isoformat()
        except (KeyError,ValueError,TypeError): raise Invalid('Invalid assessment date')
        if day>datetime.now(timezone.utc).date().isoformat(): raise Invalid('Future assessment date')
        findings=data.get('assessment','')
        if not isinstance(findings,str) or len(findings)>10000: raise Invalid('Invalid findings')
        bp=data.get('benefit_period')
        if type(bp) is not int or not 1<=bp<=100: raise Invalid('Invalid benefit period')
        current=metrics(data.get('metrics',{}))
        if 'weight_lb' in current:
            try: weight_date=date.fromisoformat(data.get('form',{}).get('clinical',{}).get('currentDate','')).isoformat()
            except (ValueError,TypeError,AttributeError): raise Invalid('Current weight requires a measurement date')
            if weight_date!=day: raise Invalid('Current structured weight must be measured on assessment date')
        observation=data.get('prognosis_observation','not_assessed')
        reason=data.get('prognosis_reason','')
        if observation not in ('not_assessed','no_concern','change','concern') or not isinstance(reason,str) or len(reason)>1000:
            raise Invalid('Invalid prognosis observation')
        if observation!='not_assessed' and visit_type not in ('Admission','Routine nursing visit','PRN visit','Recertification','Face-to-face'):
            raise Invalid('Record prognosis observations on a clinical encounter')
        row={'prognosis_observation':observation,'prognosis_reason':reason.strip(),'patient_id':pid,'visit_id':vid,'version':version+1,'status':'draft','assessment_date':day,'visit_type':visit_type,'benefit_period':bp,'assessment':findings,'metrics':current,'form':bounded(data.get('form',{})),'created_at':previous['created_at'] if previous else now(),'created_by':self.sub}
        if action=='finalize_visit':
            history=list(x for x in self.query(prefix) if x['status']=='final')
            if not previous or previous.get('review',{}).get('status')!='draft_ready':
                raise Conflict('Review this draft before finalizing')
            if previous.get('history_fingerprint')!=history_fingerprint(history):
                raise Conflict('Chart history changed; review again')
            for k in ('assessment_date','visit_type','benefit_period','assessment','metrics','form','prognosis_observation','prognosis_reason'):
                if row[k]!=previous.get(k,{'prognosis_observation':'not_assessed','prognosis_reason':''}.get(k)): raise Conflict('Findings changed; review again')
            narrative=body.get('approved_narrative',previous['review']['narrative'])
            if not isinstance(narrative,str) or not narrative.strip() or len(narrative)>20000:
                raise Invalid('A clinician-approved narrative of 1–20,000 characters is required')
            row.update(status='final',review={**previous['review'],'narrative':narrative},
                       generated_narrative=previous['review']['narrative'],finalized_at=now(),finalized_by=self.sub,
                       comparison=previous['comparison'],baseline_comparison=previous['baseline_comparison'],
                       prior_visit_id=previous['prior_visit_id'],baseline_visit_id=previous['baseline_visit_id'],
                       prior_comparison_date=previous.get('prior_comparison_date'),baseline_comparison_date=previous.get('baseline_comparison_date'))
            return {'visit':self.finalize(profile,previous,sk,row)}
        if action=='review_visit':
            if not findings.strip(): raise Invalid('Assessment findings required')
            if observation in ('change','concern') and not reason.strip(): raise Invalid('Describe the observed findings behind the prognosis concern')
            all_history=[x for x in self.query(prefix) if x['status']=='final']
            row['history_fingerprint']=history_fingerprint(all_history)
            history=sorted((x for x in all_history if x['assessment_date']<=day),key=history_order)
            clinical_history=[x for x in history if x['visit_type'] not in ('IDG','CTI evidence summary')]
            candidates=([x for x in history if x['visit_type']=='IDG'] if visit_type=='IDG' else [x for x in clinical_history if x['benefit_period']<bp] if visit_type=='Recertification' else clinical_history)
            prior=candidates[-1] if candidates else None
            baseline=next((x for x in history if x['visit_type']=='Admission'),None)
            row['comparison']=compare(current,prior['metrics']) if prior else {}
            row['baseline_comparison']=compare(current,baseline['metrics']) if baseline else {}
            row['prior_visit_id']=prior['visit_id'] if prior else None
            row['baseline_visit_id']=baseline['visit_id'] if baseline else None
            row['prior_comparison_date']=prior['assessment_date'] if prior else None
            row['baseline_comparison_date']=baseline['assessment_date'] if baseline else None
            patient={**profile['profile'],'patient_id':pid,'visit_type':visit_type,'benefit_period':bp,'assessment':findings}
            patient.pop('name',None)
            patient['current_structured_findings']=safe_json(current)
            if 'pps' in current: patient['current_pps']=int(current['pps'])
            if prior and 'pps' in prior['metrics']: patient['previous_pps']=int(prior['metrics']['pps'])
            if row['comparison']: patient['verified_prior_comparison']={'assessment_date':prior['assessment_date'],'metrics':safe_json(row['comparison'])}
            if row['baseline_comparison']: patient['verified_admission_comparison']={'assessment_date':baseline['assessment_date'],'metrics':safe_json(row['baseline_comparison'])}
            if visit_type in ('IDG','CTI evidence summary','Face-to-face','Recertification'):
                patient['dated_prior_findings']=[{'date':x['assessment_date'],'type':x['visit_type'],'benefit_period':x['benefit_period'],'metrics':safe_json(x['metrics']),'assessment':x['assessment'][:1500]} for x in history[-8:]]
            output=review(safe_json(patient))
            if output.get('status')!='draft_ready':
                return {'visit':self.put(sk,row,version if version else None),'review':output}
            row['review']=bounded(output,60000)
        return {'visit':self.put(sk,row,version if version else None)}
