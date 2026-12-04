"""Offline synthetic tests; no boto3 installation or cloud credentials required."""
import sys, types, unittest, json, copy, base64, os, io
from unittest.mock import patch, Mock
from decimal import Decimal

class ClientError(Exception):
    def __init__(self,response,operation='PutItem'):
        self.response=response
        super().__init__(operation)

class Condition:
    def __init__(self,parts): self.parts=parts
    def __and__(self,other): return Condition(self.parts+other.parts)
class Key:
    def __init__(self,name): self.name=name
    def eq(self,value): return Condition([(self.name,'eq',value)])
    def begins_with(self,value): return Condition([(self.name,'prefix',value)])
boto=types.ModuleType('boto3')
boto.resource=Mock(side_effect=AssertionError('Unexpected AWS resource call'))
boto.client=Mock(side_effect=AssertionError('Unexpected AWS client call'))
dynamo=types.ModuleType('boto3.dynamodb')
conditions=types.ModuleType('boto3.dynamodb.conditions');conditions.Key=Key
ddb_types=types.ModuleType('boto3.dynamodb.types')
ddb_types.TypeSerializer=type('TypeSerializer',(),{'serialize':lambda self,v:{'mock':copy.deepcopy(v)}})
botocore=types.ModuleType('botocore')
exceptions=types.ModuleType('botocore.exceptions');exceptions.ClientError=ClientError
sys.modules.update({'boto3':boto,'boto3.dynamodb':dynamo,'boto3.dynamodb.conditions':conditions,'boto3.dynamodb.types':ddb_types,'botocore':botocore,'botocore.exceptions':exceptions})

import patient_store as ps
import lambda_function as lf
import transcription as voice

class FakeTable:
    name='mock-table'
    def __init__(self): self.rows={};self.pages=0;self.before_transaction=None
    def get_item(self,Key,**kw): return {'Item':copy.deepcopy(self.rows.get((Key['PK'],Key['SK'])))}
    def put_item(self,Item,ConditionExpression,**kw):
        key=(Item['PK'],Item['SK']);old=self.rows.get(key)
        if ConditionExpression=='attribute_not_exists(PK)': ok=old is None
        elif ':old' in kw['ExpressionAttributeValues']:
            vs=kw['ExpressionAttributeValues']
            ok=old is not None and old['status']==vs[':old'] and old['updated_at']==vs[':at']
        else: ok=old is not None and old['status']=='draft' and old['version']==kw['ExpressionAttributeValues'][':v']
        if not ok: raise ClientError({'Error':{'Code':'ConditionalCheckFailedException'}})
        self.rows[key]=copy.deepcopy(Item)
    def transact_write_items(self,TransactItems):
        if self.before_transaction:
            hook,self.before_transaction=self.before_transaction,None
            hook()
        update,put=TransactItems[0]['Update'],TransactItems[1]['Put']
        def unwrap(d): return {k:v['mock'] for k,v in d.items()}
        key=unwrap(update['Key']); item=unwrap(put['Item'])
        u=unwrap(update['ExpressionAttributeValues']); p=unwrap(put['ExpressionAttributeValues'])
        profile=self.rows[(key['PK'],key['SK'])]; draft=self.rows[(item['PK'],item['SK'])]
        if profile['updated_at']!=u[':old'] or profile['status']!=u[':status'] or draft['status']!=p[':draft'] or draft['version']!=p[':v']:
            raise ClientError({'Error':{'Code':'TransactionCanceledException'},'CancellationReasons':[{'Code':'ConditionalCheckFailed'}]})
        profile.update(updated_at=u[':now'],updated_by=u[':actor'],chart_revision=u[':rev'])
        self.rows[(item['PK'],item['SK'])]=copy.deepcopy(item)
    def query(self,KeyConditionExpression,ExclusiveStartKey=None,**kw):
        self.pages+=1
        pk=KeyConditionExpression.parts[0][2];prefix=KeyConditionExpression.parts[1][2]
        keys=sorted(k for k in self.rows if k[0]==pk and k[1].startswith(prefix))
        if ExclusiveStartKey: keys=[k for k in keys if k>(ExclusiveStartKey['PK'],ExclusiveStartKey['SK'])]
        page={'Items':[copy.deepcopy(self.rows[k]) for k in keys[:1]]}
        if len(keys)>1: page['LastEvaluatedKey']={'PK':keys[0][0],'SK':keys[0][1]}
        return page
    def update_item(self,Key,ExpressionAttributeValues,**kw):
        row=self.rows[(Key['PK'],Key['SK'])]
        row.update(status=ExpressionAttributeValues[':s'],updated_at=ExpressionAttributeValues[':at'],updated_by=ExpressionAttributeValues[':by'])
        return {'Attributes':copy.deepcopy(row)}

def output(patient):
    return {'status':'draft_ready','narrative':'Synthetic narrative','interventions':[],'documentation_flags':[],'recommended_assessments':[],'follow_up_questions':[]}

def event(body,sub='test-user'):
    return {'requestContext':{'apiId':'4g8wxib8td','authorizer':{'jwt':{'claims':{'sub':sub,'token_use':'access','iss':'https://cognito-idp.us-east-1.amazonaws.com/us-east-1_J3HRGAyFZ','client_id':'328ea78t9fbo3cb123pm6vhriu','cognito:groups':['Administrators']}}}},'routeKey':'POST /review','body':json.dumps({'synthetic_data':True,**body})}

class StoreTest(unittest.TestCase):
    def setUp(self):
        self.table=FakeTable();self.store=ps.Store('test-user',self.table,self.table)
        self.profile={'name':'Fictional patient','age':84,'sex':'Female','diagnosis':'Alzheimer disease','comorbidities':[]}
        self.dispatch('create_patient',profile=self.profile)
    def dispatch(self,action,**kw):
        return self.store.dispatch({'action':action,'patient_id':'fictional-1',**kw},output)
    def assessment(self,day='2026-01-01',visit_type='Admission',weight=100):
        return {'assessment_date':day,'visit_type':visit_type,'benefit_period':1,'assessment':'FAST: 7C','metrics':{'pps':40,'fast':'7C','weight_lb':weight,'mac_cm':25,'adl_dependence':5},'form':{'clinical':{'currentDate':day}}}
    def finalize(self,vid,data):
        reviewed=self.dispatch('review_visit',visit_id=vid,assessment=data)['visit']
        return self.dispatch('finalize_visit',visit_id=vid,version=reviewed['version'],assessment=data)['visit']
    def test_persistence_and_isolation(self):
        new=ps.Store('test-user',self.table,self.table)
        self.assertEqual(new.dispatch({'action':'list_patients'},output)['patients'][0]['profile'],self.profile)
        other=ps.Store('other-user',self.table)
        self.assertEqual(other.dispatch({'action':'list_patients'},output)['patients'],[])
        with self.assertRaises(ps.Missing): other.dispatch({'action':'get_chart','patient_id':'fictional-1'},output)
    def test_duplicate_profile(self):
        with self.assertRaises(ps.Conflict): self.dispatch('create_patient',profile=self.profile)
    def test_draft_stale_and_final_immutable(self):
        a=self.assessment()
        draft=self.dispatch('save_draft',visit_id='v1',assessment=a)['visit']
        self.assertEqual(draft['version'],1)
        with self.assertRaises(ps.Conflict): self.dispatch('save_draft',visit_id='v1',assessment=a)
        reviewed=self.dispatch('review_visit',visit_id='v1',version=1,assessment=a)['visit']
        with self.assertRaises(ps.Conflict): self.dispatch('finalize_visit',visit_id='v1',version=2,assessment={**a,'assessment':'changed'})
        final=self.store.dispatch({'action':'finalize_visit','patient_id':'fictional-1','visit_id':'v1','version':2,'assessment':a},Mock(side_effect=AssertionError('Must not regenerate')))['visit']
        self.assertEqual(final['review'],reviewed['review'])
        self.assertEqual(final['status'],'final')
        with self.assertRaises(ps.Conflict): self.dispatch('save_draft',visit_id='v1',version=3,assessment=a)
    def test_longitudinal_and_pagination(self):
        self.finalize('v1',self.assessment())
        row=self.finalize('v2',self.assessment('2026-02-01','Routine nursing visit',90))
        self.assertEqual(row['comparison']['weight_lb']['percent'],Decimal('-10'))
        self.assertEqual(row['baseline_visit_id'],'v1')
        self.assertEqual(row['comparison']['pps']['changed'],False)
        chart=self.dispatch('get_chart')
        self.assertEqual(len(chart['visits']),2)
        self.assertEqual(chart['baseline']['visit_id'],'v1')
        self.assertGreater(self.table.pages,2)
    def test_missing_values_not_carried(self):
        self.finalize('v1',self.assessment())
        a=self.assessment('2026-02-01','Routine nursing visit');a['metrics']={}
        row=self.finalize('v2',a)
        self.assertEqual(row['comparison'],{})
        self.assertEqual(row['metrics'],{})
    def test_invalid_measurements(self):
        for key,value in [('pps',45),('weight_lb',0),('fast','7Z'),('adl_dependence',7)]:
            a=self.assessment();a['metrics'][key]=value
            with self.assertRaises(ps.Invalid): self.dispatch('save_draft',visit_id='bad',assessment=a)
    def test_unreviewed_finalize(self):
        a=self.assessment()
        self.dispatch('save_draft',visit_id='v1',assessment=a)
        with self.assertRaises(ps.Conflict): self.dispatch('finalize_visit',visit_id='v1',version=1,assessment=a)
    def test_status(self):
        self.assertEqual(self.dispatch('set_patient_status',status='inactive')['patient']['status'],'inactive')
    def test_auth_and_synthetic_gate(self):
        self.assertEqual(lf.lambda_handler({'synthetic_data':True},None)['statusCode'],401)
        e=event({'action':'list_patients'});e['requestContext']['authorizer']['jwt']['claims'].pop('sub')
        self.assertEqual(lf.lambda_handler(e,None)['statusCode'],401)
        e=event({'action':'list_patients'});e['requestContext']['authorizer']['jwt']['claims']['cognito:groups']=[]
        self.assertEqual(lf.lambda_handler(e,None)['statusCode'],403)
        self.assertEqual(lf.lambda_handler(event({'synthetic_data':False}),None)['statusCode'],400)
        with patch.object(lf,'Store',return_value=self.store):
            self.assertEqual(lf.lambda_handler(event({'action':'list_patients'}),None)['statusCode'],200)
    def test_legacy_review_and_clinical_validation(self):
        p={'diagnosis':'Alzheimer disease','visit_type':'Admission','assessment':'No stage'}
        self.assertTrue(lf.required(p))
        p['assessment']='FAST: 7C';self.assertFalse(lf.required(p))
        p['visit_type']='Routine nursing visit';p['assessment']='Stable';self.assertFalse(lf.required(p))
        with patch.object(lf,'call_ai',side_effect=output):
            self.assertEqual(lf.lambda_handler(event({'patient':p}),None)['statusCode'],200)
    def test_second_finalization_cannot_commit_stale_history(self):
        a=self.assessment()
        first=self.dispatch('review_visit',visit_id='first',assessment=a)['visit']
        second=self.dispatch('review_visit',visit_id='second',assessment=a)['visit']
        self.table.before_transaction=lambda: self.dispatch('finalize_visit',visit_id='second',version=second['version'],assessment=a)
        with self.assertRaisesRegex(ps.Conflict,'chart or draft changed'):
            self.dispatch('finalize_visit',visit_id='first',version=first['version'],assessment=a)
        visits={row['visit_id']:row for row in self.dispatch('get_chart')['visits']}
        self.assertEqual(visits['first']['status'],'draft')
        self.assertEqual(visits['second']['status'],'final')
    def test_approved_narrative_and_immutable_addendum(self):
        a=self.assessment()
        reviewed=self.dispatch('review_visit',visit_id='v1',assessment=a)['visit']
        saved=self.dispatch('finalize_visit',visit_id='v1',version=reviewed['version'],assessment=a,approved_narrative='Fictional clinician correction.')['visit']
        self.assertEqual(saved['review']['narrative'],'Fictional clinician correction.')
        self.assertEqual(saved['generated_narrative'],'Synthetic narrative')
        self.dispatch('add_addendum',visit_id='v1',addendum_id='one',note='Synthetic addendum.')
        self.assertEqual(self.dispatch('get_chart')['visits'][0],saved)
        self.assertEqual(self.dispatch('get_chart')['addenda'][0]['note'],'Synthetic addendum.')
    def test_team_target_list_and_completion(self):
        work=self.dispatch('schedule_work',work_id='one',due_date='2026-01-19',category='IDG')['work_item']
        self.assertEqual(self.dispatch('command_center')['work_items'],[work])
        complete=self.dispatch('complete_work',work_id='one')['work_item']
        self.assertEqual(complete['status'],'complete')
        self.assertEqual(self.dispatch('complete_work',work_id='one')['work_item'],complete)
        with self.assertRaises(ps.Invalid):
            self.dispatch('schedule_work',work_id='two',due_date='wrong',category='IDG')
    def test_idg_and_recert_use_distinct_references(self):
        admission=self.finalize('base',self.assessment())
        idg=self.finalize('old-idg',self.assessment('2026-01-04','IDG'))
        self.finalize('later-routine',self.assessment('2026-01-06','Routine nursing visit'))
        next_idg=self.dispatch('review_visit',visit_id='new-idg',assessment=self.assessment('2026-01-09','IDG'))['visit']
        recert=self.dispatch('review_visit',visit_id='recert',assessment={**self.assessment('2026-01-10','Recertification'),'benefit_period':2})['visit']
        self.assertEqual(next_idg['prior_visit_id'],idg['visit_id'])
        self.assertEqual(recert['prior_visit_id'],'later-routine')
        self.assertEqual(recert['baseline_visit_id'],admission['visit_id'])
    def test_prognosis_dated_trend_and_review_lifecycle(self):
        a=self.assessment()
        self.finalize('baseline',a)
        p={**self.assessment('2026-02-01','Routine nursing visit',92),
           'prognosis_observation':'concern','prognosis_reason':'Fictional acute change described.'}
        self.finalize('flagged',p)
        self.finalize('unassessed',self.assessment('2026-02-03','Routine nursing visit',92))
        finding=self.dispatch('command_center')['patients'][0]['prognosis']
        self.assertEqual(finding['observation']['visit_id'],'flagged')
        self.assertEqual(finding['signals'][0]['current_date'],'2026-02-03')
        self.assertIsNone(finding['review'])
        with self.assertRaises(ps.Conflict):
            self.dispatch('review_prognosis',visit_id='baseline',decision='dismissed',note='Fictional review.')
        self.dispatch('review_prognosis',visit_id='flagged',decision='dismissed',note='Fictional review.')
        self.assertEqual(self.dispatch('get_chart')['prognosis']['review']['decision'],'dismissed')
        with self.assertRaises(ps.Conflict):
            self.dispatch('review_prognosis',visit_id='flagged',decision='confirmed',note='Cannot overwrite the review.')
        new={**self.assessment('2026-02-04','Routine nursing visit',91),'prognosis_observation':'change','prognosis_reason':'New fictional observation.'}
        self.finalize('new',new)
        self.assertIsNone(self.dispatch('get_chart')['prognosis']['review'])
        clear={**self.assessment('2026-02-06','Routine nursing visit',91),'prognosis_observation':'no_concern'}
        self.finalize('cleared',clear)
        self.assertIsNone(self.dispatch('get_chart')['prognosis']['observation'])
    def test_prognosis_requires_observed_evidence(self):
        a={**self.assessment(),'prognosis_observation':'concern'}
        with self.assertRaisesRegex(ps.Invalid,'observed findings'):
            self.dispatch('review_visit',visit_id='flag',assessment=a)
    def test_benefit_versions_and_distinct_coverage_days(self):
        self.dispatch('save_benefit_plan',change_id='v1',period=1,start='2026-01-01',end='2026-02-01')
        self.dispatch('save_benefit_plan',change_id='v2',period=1,start='2026-01-01',end='2026-02-15')
        with self.assertRaises(ps.Invalid):
            self.dispatch('save_benefit_plan',change_id='v3',period=1,start='2026-12-01',end='2026-02-01')
        self.dispatch('save_coverage_plan',plan_id='coverage',from_date='2026-01-01',through_date='2026-01-03',target_days=2)
        self.finalize('a',self.assessment())
        self.finalize('b',self.assessment(visit_type='PRN visit'))
        self.finalize('c',self.assessment('2026-01-02','IDG'))
        chart=self.dispatch('get_chart')
        self.assertEqual([x['end'] for x in chart['benefit_plans']],['2026-02-01','2026-02-15'])
        self.assertEqual(chart['coverage'][0]['documented_days'],1)
        self.finalize('d',self.assessment('2026-01-02','Routine nursing visit'))
        self.assertEqual(self.dispatch('command_center')['patients'][0]['coverage'][0]['documented_days'],2)
    def test_provider_transcription_is_explicit_and_off_by_default(self):
        clip=base64.b64encode(b'RIFF'+bytes(20)).decode()
        data={'action':'transcribe_audio','content_type':'audio/wav','audio_b64':clip}
        with patch.dict(os.environ,{'SYNTHETIC_TRANSCRIPTION_PROVIDER':''}):
            self.assertFalse(json.loads(lf.lambda_handler(event({'action':'capabilities'}),None)['body'])['provider_transcription'])
            self.assertEqual(lf.lambda_handler(event(data),None)['statusCode'],403)
        with patch.dict(os.environ,{'SYNTHETIC_TRANSCRIPTION_PROVIDER':'openai','OPENAI_SECRET_NAME':'synthetic-secret'}):
            self.assertEqual(lf.lambda_handler(event(data),None)['statusCode'],400)
            payload={**data,'external_audio_consent':True}
            self.assertEqual(lf.lambda_handler(event({**payload,'audio_b64':'invalid'}),None)['statusCode'],400)
            with patch.object(voice.boto3,'client') as secrets, patch.object(voice.urllib.request,'urlopen',return_value=io.BytesIO(b'{"text":"Fictional transcript."}')) as request:
                secrets.return_value.get_secret_value.return_value={'SecretString':'{"OPENAI_API_KEY":"synthetic-not-a-key"}'}
                result=lf.lambda_handler(event(payload),None)
                self.assertEqual(result['statusCode'],200)
                self.assertEqual(json.loads(result['body'])['transcript'],'Fictional transcript.')
                req=request.call_args.args[0]
                self.assertEqual(req.full_url,'https://api.openai.com/v1/audio/transcriptions')
                self.assertIn(b'gpt-transcribe',req.data)
                self.assertIn(b'RIFF',req.data)
    def test_no_client_identity(self):
        a=self.assessment()
        row=self.dispatch('save_draft',visit_id='v1',assessment={**a,'created_by':'attacker'},created_by='attacker')['visit']
        self.assertEqual(row['created_by'],'test-user')

if __name__=='__main__': unittest.main()
