'use strict';
const domain='https://us-east-1j3hrgayfz.auth.us-east-1.amazoncognito.com', client='328ea78t9fbo3cb123pm6vhriu', redirect='https://dev.d179iuxfb5pyoj.amplifyapp.com/', api='https://4g8wxib8td.execute-api.us-east-1.amazonaws.com/review';
const $=id=>document.getElementById(id), b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');let token=null,expires=0;
function status(s){$('status').textContent=s}function signed(){ $('login').hidden=true;$('logout').hidden=false;$('workspace').hidden=false;status('Signed in. Confirm fictional data to load the directory.'); }function unsigned(s){token=null;$('login').hidden=false;$('logout').hidden=true;$('workspace').hidden=true;status(s)}
$('login').onclick=async()=>{try{const verifier=b64(crypto.getRandomValues(new Uint8Array(32))),state=b64(crypto.getRandomValues(new Uint8Array(24)));sessionStorage.setItem('sh-pkce',JSON.stringify({verifier,state}));const challenge=b64(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier)));location.assign(domain+'/oauth2/authorize?'+new URLSearchParams({client_id:client,response_type:'code',redirect_uri:redirect,scope:'openid email',state,code_challenge:challenge,code_challenge_method:'S256'}))}catch(e){status('Unable to start sign-in.')}};
$('logout').onclick=()=>{token=null;sessionStorage.removeItem('sh-pkce');location.assign(domain+'/logout?'+new URLSearchParams({client_id:client,logout_uri:redirect}))};
async function init(){const p=new URLSearchParams(location.search);if(!p.has('code')&&!p.has('error')){unsigned('Sign in to begin.');return}history.replaceState(null,'',location.pathname);try{const saved=JSON.parse(sessionStorage.getItem('sh-pkce')||'null');sessionStorage.removeItem('sh-pkce');if(!saved||p.get('state')!==saved.state||!p.get('code'))throw Error();const r=await fetch(domain+'/oauth2/token',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({grant_type:'authorization_code',client_id:client,redirect_uri:redirect,code:p.get('code'),code_verifier:saved.verifier}),cache:'no-store'});if(!r.ok)throw Error();const data=await r.json();if(!data.access_token)throw Error();token=data.access_token;expires=Date.now()+Number(data.expires_in||0)*1000;signed()}catch(e){unsigned('Sign-in exchange could not be completed. Please sign in again.')}}

const patients=[];let selected=null,busy=false,answers=[],workspaceMode='nursing',currentChart=null;const fields=['function','nutrition','symptoms','interventions','assessment'];
for(const id of ['pps','prior']){for(const n of ['',...Array.from({length:11},(_,i)=>i*10)]){const o=document.createElement('option');o.value=n;o.textContent=n===''?'Not assessed / unknown':n+'%';$(id).append(o)}}
function directory(){ $('patients').replaceChildren();for(const p of patients.filter(p=>[p.name,p.diagnosis,p.patient_id].join(' ').toLowerCase().includes($('searchPatients').value.toLowerCase())&&($('statusFilter').value==='all'||p.status===$('statusFilter').value))){const b=document.createElement('button');b.className='patient'+(p===selected?' active':'');b.textContent=p.name+' · '+(p.status||'active');b.disabled=busy;b.onclick=()=>select(p);$('patients').append(b)}}
const localDay=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const workflow={nursing:['Nursing documentation',null],idg:['IDG review · compare since the last IDG','IDG'],recert:['Recertification · compare with admission and prior benefit period','Recertification'],f2f:['NP face-to-face · distinguish encounter findings from chart history','Face-to-face'],physician:['Physician CTI · evidence handoff, not the signed certification','CTI evidence summary']};
function resetObservation(){$('prognosisObservation').value='not_assessed';$('prognosisReason').value='';$('prognosisPanel').hidden=!['Admission','Routine nursing visit','PRN visit','Recertification','Face-to-face'].includes($('visitType').value)}
function select(p){if(busy)return;selected=p;currentChart=null;resetVoice();draftId=crypto.randomUUID(); draftVersion=0; $('adlCount').value=''; $('assessmentDate').value=localDay();$('profile').hidden=true;$('visit').hidden=false;$('patientTitle').textContent=p.name;$('summary').textContent=[p.patient_id,p.age+' years',p.sex,p.diagnosis,...p.comorbidities,p.status||'active'].join(' · ');$('changeStatus').textContent=p.status==='inactive'?'Mark active':'Mark inactive';for(const f of fields)$(f).value='';$('result').replaceChildren();answers=[];$('confirm').checked=false;$('visitType').value=workflow[workspaceMode]?.[1]||'Routine nursing visit';$('workspaceHint').textContent=workflow[workspaceMode]?.[0]||'Nursing documentation';$('bp').value=1;$('pps').value='';$('prior').value='';resetObservation();const d=p.diagnosis.toLowerCase();$('guidance').textContent=/alzheimer|dementia/.test(d)?'Consider FAST, speech, mobility, continence, intake and interval complications.':/heart|cardiac/.test(d)?'Consider NYHA, symptoms at rest, functional limitations and treatment.':/respir|pulmon|copd/.test(d)?'Consider dyspnea, oxygen needs, respiratory symptoms and interval changes.':/malnutrition|cachexia/.test(d)?'Consider dated weight, MAC, intake, wasting, function and contributing conditions.':'Describe disease-specific findings, function, symptom burden and clinical trajectory.';clinical();$('savedVisits').replaceChildren();updateClosure();directory();loadChart(p,true)}
$('new').onclick=()=>{if(busy)return;$('profileForm').reset();$('profile').hidden=false;$('visit').hidden=true};$('profileForm').onsubmit=async e=>{e.preventDefault();if(busy)return;const raw=$('comorbidities').value.trim(),name=$('name').value.trim(),diagnosis=$('diagnosis').value.trim();if(!raw||!name||!diagnosis)return;const p={patient_id:crypto.randomUUID(),status:'active',name,age:Number($('age').value),sex:$('sex').value,diagnosis,location:$('location').value.trim(),clinician:$('clinician').value.trim(),comorbidities:/^none$/i.test(raw)?[]:raw.split(',').map(x=>x.trim()).filter(Boolean)};if(!p.comorbidities.length&&!/^none$/i.test(raw))return;busy=true;directory();try{await persist('create_patient',{patient_id:p.patient_id,profile:p});patients.push(p);busy=false;select(p);if(workspaceMode==='nursing'){$('visitType').value='Admission';clinical();resetObservation()}}catch(e){status(e.message)}finally{busy=false;directory()}};

const clinicalValues=()=>Object.fromEntries([...$('clinical').querySelectorAll('input,select')].map(e=>[e.id,e.value]));
function clinical(keep=false){if(!selected)return;setVisitPrompts();const previous=keep?clinicalValues():{},d=selected.diagnosis.toLowerCase(), old=currentChart?.metrics||{};$('clinical').replaceChildren();$('comparison').textContent='';
function field(id,label,options,type='text'){const l=document.createElement('label'),s=document.createElement('span'),e=document.createElement(options?'select':'input');s.textContent=label+(old[id]?' (previous: '+old[id]+')':'');e.id=id;if(options){for(const v of ['',...(old[id]?['Unchanged — confirmed']:[]),...options]){const o=document.createElement('option');o.value=v;o.textContent=v||'Select / not assessed';e.append(o)}}else{e.type=type;if(type==='number'){e.min='0.01';e.step='any'}}e.oninput=compare;l.append(s,e);$('clinical').append(l);return e}
const req=/admission|recert|face-to-face/i.test($('visitType').value)?' · address for this template':'';
if(/alzheimer|dementia/.test(d+' '+selected.comorbidities.join(' '))){field('fast','FAST'+req,['1','2','3','4','5','6A','6B','6C','6D','6E','7A','7B','7C','7D','7E','7F','Not assessed','Unable to assess / not applicable']);field('fastReason','FAST exception reason and alternative evidence');}
if(/heart failure|chf|cardiac|cardiomyopathy|heart disease/.test(d+' '+selected.comorbidities.join(' '))){field('nyha','NYHA'+req,['I','II','III','IV','Not assessed','Unable to assess / not applicable']);field('nyhaReason','NYHA exception reason and alternative evidence');}
{for(const prefix of ['current','previous']){field(prefix+'Weight',prefix+' weight (lb)'+(/malnutrition|cachexia|protein.calorie/.test(d)?req:''),null,'number');field(prefix+'Date',prefix+' weight date',null,'date');field(prefix+'Reason',prefix+' weight unavailable: reason and alternative evidence');}field('currentMAC','Current MAC (cm)',null,'number');field('previousMAC','Previous MAC (cm)',null,'number');}
const cond=d+' '+selected.comorbidities.join(' ');
if(/respir|pulmon|copd/.test(cond))field('respiratory','Dyspnea, oxygen use and change since prior encounter');
if(/cancer|malignan|neoplasm/.test(cond))field('cancer','Cancer course, symptoms and effect on function');
if(/malnutrition|cachexia|protein.calorie/.test(cond))field('intake','Intake, wasting and effect on function');
for(const [id,value] of Object.entries(previous))if($('clinical').contains($(id)))$(id).value=value;
compare();
}
function compare(){const v=clinicalValues(),a=Number(v.currentWeight),b=Number(v.previousWeight),c=Number(v.currentMAC),d=Number(v.previousMAC);$('comparison').textContent=[a>0&&b>0&&v.currentDate&&v.previousDate&&v.currentDate>v.previousDate?'Weight change: '+((a-b)/b*100).toFixed(1)+'%': '',c>0&&d>0?'MAC change: '+(c-d).toFixed(1)+' cm':''].filter(Boolean).join(' · ')}
function clinicalText(){const v=clinicalValues(), lines=[];for(const [id,label] of [['fast','FAST'],['nyha','NYHA']]){let x=v[id];if(x==='Unchanged — confirmed')x=currentChart?.metrics[id];if(x==='Unable to assess / not applicable'){if(v[id+'Reason']?.trim())lines.push(label+': unable to assess - '+v[id+'Reason'].trim())}else if(x)lines.push(label+': '+x)}for(const prefix of ['current','previous']){const label=prefix==='current'?'Current weight':'Previous weight';if(Number(v[prefix+'Weight'])>0&&v[prefix+'Date'])lines.push(label+': '+v[prefix+'Weight']+' lb '+v[prefix+'Date']);else if(v[prefix+'Reason']?.trim())lines.push(label+': unavailable - '+v[prefix+'Reason'].trim())}for(const id of ['currentMAC','previousMAC'])if(Number(v[id])>0)lines.push(id+': '+v[id]+' cm');for(const [id,label] of [['respiratory','Respiratory findings'],['cancer','Cancer findings'],['intake','Nutrition findings']])if(v[id]?.trim())lines.push(label+': '+v[id].trim());return lines.join('\n')}
function setVisitPrompts(){
 const prompts={
  'IDG':['Function and changes since last IDG','Intake, weight and nutrition changes','Symptoms and unresolved care needs','Interventions, response and care-plan changes discussed'],
  'Recertification':['Function now versus prior benefit period','Dated nutrition and weight changes','Disease course and contradictory findings','Treatments and documented response'],
  'Face-to-face':['Function observed in this encounter','Intake or measurements obtained in this encounter','Exam findings, symptoms and source of historical information','Interventions and response'],
  'CTI evidence summary':['Dated function evidence','Dated nutrition evidence','Disease trajectory and contradictory evidence','Interventions and response relevant to physician review']
 };
 const fallback=['Function / ADLs','Nutrition / weight / MAC','Symptoms / disease findings','Interventions and response'];
 const chosen=prompts[$('visitType').value]||fallback;
 ['function','nutrition','symptoms','interventions'].forEach((k,i)=>{$(k).closest('label').querySelector('span').textContent=chosen[i]});
}
$('visitType').onchange=()=>{setVisitPrompts();clinical(true);if($('prognosisPanel').hidden!==!['Admission','Routine nursing visit','PRN visit','Recertification','Face-to-face'].includes($('visitType').value))resetObservation()};
function updateClosure(){const closed=['discharged','deceased'].includes(selected?.status);for(const id of ['changeStatus','closePatient','newVisit','saveDraft','review'])$(id).disabled=closed;for(const id of ['scheduleForm','benefitForm','coverageForm'])$(id).hidden=closed}
function render(v){$('result').replaceChildren();for(const [key,label] of Object.entries({documentation_flags:'Documentation flags',recommended_assessments:'Recommended assessments',follow_up_questions:'Follow-up questions',narrative:'Draft narrative',interventions:'Interventions'})){const val=v[key];if(!val||!val.length)continue;const h=document.createElement('h3');h.textContent=label;$('result').append(h);if(key==='follow_up_questions'&&Array.isArray(val)){for(const q of val){const l=document.createElement('label'),sp=document.createElement('span'),t=document.createElement('textarea');sp.textContent=q;t.placeholder='Answer, or state not assessed / unavailable';t.maxLength=2000;l.append(sp,t);$('result').append(l);answers.push({q,t})}const b=document.createElement('button');b.textContent='Submit follow-up answers';b.onclick=()=>review(true);$('result').append(b)}else if(Array.isArray(val)){const ul=document.createElement('ul');for(const item of val){const li=document.createElement('li');li.textContent=String(item);ul.append(li)}$('result').append(ul)}else{const p=document.createElement('pre');p.textContent=String(val);$('result').append(p)}}}
async function review(follow){
 if(busy||!selected||!$('confirm').checked){status('Confirm fictional data before submitting.');return}
 if(follow){const filled=answers.filter(a=>a.t.value.trim());if(!filled.length){status('Answer at least one question.');return}
 $('assessment').value+='\n'+filled.map(a=>'Question: '+a.q+'\nClinician answer: '+a.t.value.trim()).join('\n')}
 const input=snapshot(); if(!input.assessment.assessment.trim()){status('Enter assessment findings before reviewing.');return}
 busy=true;directory();answers=[];$('review').disabled=true;$('result').replaceChildren();status('Reviewing…');
 const locked=[...$('visit').querySelectorAll('input,select,textarea')].filter(e=>!e.disabled);locked.forEach(e=>e.disabled=true);
 try{
  const saved=await persist('review_visit',input);draftVersion=saved.visit.version;const outcome=saved.visit.review||saved.review;
  if(!outcome)throw Error('Review missing');
  const reviewedSnapshot=JSON.stringify(snapshot());
  render(outcome);status(outcome.status==='draft_ready'?'Review the draft narrative before finalizing.':'Draft saved. Address the required items and review again.');
  if(outcome.status==='draft_ready'){
   const l=document.createElement('label'),edit=document.createElement('textarea'),b=document.createElement('button');
   l.textContent='Clinician-approved narrative';edit.value=outcome.narrative;edit.maxLength=20000;l.append(edit);
   const oldNarrative=$('result').querySelector('pre');if(oldNarrative){oldNarrative.previousElementSibling?.remove();oldNarrative.remove()}
   b.textContent='Confirm and finalize assessment';
   b.onclick=async()=>{
    if(busy||!$('confirm').checked||JSON.stringify(snapshot())!==reviewedSnapshot){status('Findings changed or confirmation was cleared. Review again before finalizing.');return}
    if(!edit.value.trim()){status('Enter a clinician-approved narrative.');return}
    b.disabled=true;busy=true;directory();
    try{await persist('finalize_visit',{...snapshot(),approved_narrative:edit.value});const p=selected;busy=false;select(p);status('Finalized assessment saved.')}
    catch(e){status(e.message);b.disabled=false}finally{busy=false;directory()}
   };$('result').append(l,b);
  }
 }catch(e){status(e.message||'Connection failed.')}finally{locked.forEach(e=>e.disabled=false);busy=false;updateClosure();directory()}
}
$('review').onclick=()=>review(false);

let draftId=null,draftVersion=0,chartGeneration=0;
async function persist(action,body={}){
 if(!token||Date.now()>=expires){unsigned('Session expired. Sign in again.');throw Error('Session expired.')}
 if(!$('confirmSynthetic').checked)throw Error('Confirm fictional information first.');
 const r=await fetch(api,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({synthetic_data:true,action,...body}),cache:'no-store'});
 if(r.status===401){unsigned('Session expired. Sign in again.');throw Error('Session expired.')}const data=await r.json().catch(()=>({}));if(!r.ok)throw Error(data.error||'Request failed. Try again.');return data;
}
async function loadPatients(){
 try{const data=await persist('list_patients');patients.splice(0,patients.length,...data.patients.map(x=>({...x.profile,patient_id:x.patient_id,status:x.status})));directory();if(patients.length)select(patients[0]);else{$('visit').hidden=true;$('profile').hidden=false}status('Patient directory loaded.')}catch(e){status(e.message)}
}
$('confirmSynthetic').onchange=()=>{if($('confirmSynthetic').checked&&token&&!busy)loadPatients()};
function snapshot(){
 const v=clinicalValues(),m={};for(const [id,key] of [['currentWeight','weight_lb'],['currentMAC','mac_cm'],['adlCount','adl_dependence']]){const x=id==='adlCount'?$(id).value:v[id];if(x!==undefined&&x!==''&&(key!=='weight_lb'||v.currentDate===$('assessmentDate').value))m[key]=Number(x)}
 for(const k of ['fast','nyha'])if(v[k]&&!/Unable|Not assessed/.test(v[k])){const val=/Unchanged/.test(v[k])?currentChart?.metrics[k]:v[k];if(val)m[k]=val;}
 if($('pps').value!=='')m.pps=Number($('pps').value);
 return {patient_id:selected.patient_id,visit_id:draftId,version:draftVersion,assessment:{assessment_date:$('assessmentDate').value,visit_type:$('visitType').value,benefit_period:Number($('bp').value),prognosis_observation:$('prognosisObservation').value,prognosis_reason:$('prognosisReason').value,metrics:m,assessment:[clinicalText(),...fields.map(f=>$(f).value.trim()?f+': '+$(f).value.trim():'')].filter(Boolean).join('\n'),form:{...Object.fromEntries(fields.map(f=>[f,$(f).value])),clinical:v,pps:$('pps').value,prior:$('prior').value,adlCount:$('adlCount').value}}};
}
$('saveDraft').onclick=async()=>{if(!selected||busy)return;busy=true;directory();$('new').disabled=true;try{const data=await persist('save_draft',snapshot());draftVersion=data.visit.version;status('Draft saved.');await loadChart(selected)}catch(e){status(e.message)}finally{busy=false;directory();$('new').disabled=false}};
async function loadChart(p,initialize=false){
 const generation=++chartGeneration;
 try{const data=await persist('get_chart',{patient_id:p.patient_id});if(generation!==chartGeneration||p!==selected)return;
 const box=$('savedVisits');box.replaceChildren();const h=document.createElement('h3');h.textContent='Patient chart and longitudinal history';box.append(h);
 const final=data.visits.filter(v=>v.status==='final').sort((a,b)=>b.assessment_date.localeCompare(a.assessment_date)||(b.finalized_at||b.created_at).localeCompare(a.finalized_at||a.created_at));
 const latest=final.find(v=>!['IDG','CTI evidence summary'].includes(v.visit_type));currentChart=latest||null;
 $('history').hidden=!latest;$('history').textContent=latest?'Last recorded clinical findings ('+latest.assessment_date+'): '+describeMetrics(latest.metrics)+' · not carried forward.':'';
 if(initialize&&draftVersion===0){if(latest)$('bp').value=latest.benefit_period;if(!latest&&data.visits.length===0&&workspaceMode==='nursing')$('visitType').value='Admission';clinical(true);resetObservation()}
 else clinical(true);
 for(const w of data.work_items||[])box.append(workRow(w));
 for(const event of data.status_history||[]){const p=document.createElement('p');p.textContent=event.created_at+': '+event.from_status+' → '+event.to_status+(event.reason?' · '+event.reason:'');box.append(p)}
 const baseline=document.createElement('p');baseline.textContent=data.baseline?'Admission baseline: '+data.baseline.assessment_date+' · '+describeMetrics(data.baseline.metrics):'No finalized admission baseline yet.';box.append(baseline); const periods=document.createElement('p');periods.textContent='Recorded benefit periods: '+(data.benefit_periods||[]).join(', ');box.append(periods);
 for(const entry of data.benefit_plans||[])box.append(paragraph('Recorded period '+entry.period+': '+entry.start+' to '+entry.end+' · entered '+entry.created_at.slice(0,10)+(entry.note?' · '+entry.note:'')));
 for(const plan of data.coverage||[])box.append(paragraph(coverageLine(plan)));
 for(const v of [...data.visits].sort((a,b)=>b.assessment_date.localeCompare(a.assessment_date)||b.created_at.localeCompare(a.created_at))){
 const d=document.createElement('details'),s=document.createElement('summary'),pre=document.createElement('pre');s.textContent=v.assessment_date+' · '+v.visit_type+' · '+v.status;pre.textContent='Recorded by '+v.created_by+' at '+v.created_at+'; updated '+v.updated_at+(v.finalized_at?'; finalized '+v.finalized_at:'')+'\n'+v.assessment+'\n'+(v.review?.narrative||'')+'\n'+(v.review?.interventions||[]).join('\n')+'\nPrevious comparison: '+describeComparison(v.comparison,v.prior_comparison_date)+'\nAdmission comparison: '+describeComparison(v.baseline_comparison,v.baseline_comparison_date);d.append(s,pre);
 if(v.status==='draft'){const b=document.createElement('button');b.textContent='Resume draft';b.disabled=['discharged','deceased'].includes(selected.status);b.onclick=()=>{if(busy)return;resetVoice();draftId=v.visit_id;draftVersion=v.version;$('assessmentDate').value=v.assessment_date;$('visitType').value=v.visit_type;$('bp').value=v.benefit_period;clinical();resetObservation();$('prognosisObservation').value=v.prognosis_observation||'not_assessed';$('prognosisReason').value=v.prognosis_reason||'';$('confirm').checked=false;for(const f of fields)$(f).value=v.form[f]||'';for(const [k,x] of Object.entries(v.form.clinical||{}))if($(k))$(k).value=x;for(const k of ['pps','prior','adlCount'])$(k).value=v.form[k]??'';$('result').replaceChildren();status('Draft resumed.');compare()};d.append(b)}
 if(v.status==='final'){for(const a of (data.addenda||[]).filter(a=>a.visit_id===v.visit_id)){const p=document.createElement('p');p.textContent='Addendum '+a.created_at+' by '+a.created_by+': '+a.note;d.append(p)}const t=document.createElement('textarea');t.placeholder='Correction or addendum (fictional only)';t.maxLength=4000;const b=document.createElement('button');b.textContent='Append addendum';b.onclick=async()=>{if(busy||!t.value.trim())return;busy=true;try{await persist('add_addendum',{patient_id:p.patient_id,visit_id:v.visit_id,addendum_id:crypto.randomUUID(),note:t.value});await loadChart(p);status('Addendum saved.')}catch(e){status(e.message)}finally{busy=false}};d.append(t,b)}box.append(d);
 }
 }catch(e){if(generation===chartGeneration)status(e.message)}
}
$('searchPatients').oninput=()=>directory();$('statusFilter').onchange=()=>directory();
$('newVisit').onclick=()=>{if(selected&&!busy)select(selected)};
$('changeStatus').onclick=async()=>{if(!selected||busy)return;busy=true;directory();try{const result=await persist('set_patient_status',{patient_id:selected.patient_id,status:selected.status==='inactive'?'active':'inactive'});selected.status=result.patient.status;$('changeStatus').textContent=selected.status==='inactive'?'Mark active':'Mark inactive';status('Patient status updated.')}catch(e){status(e.message)}finally{busy=false;directory()}};

init();

$('closePatient').onclick=async()=>{if(!selected||busy)return;const reason=$('closureReason').value.trim();if(!reason){status('Enter a closure reason.');return}busy=true;directory();try{const p=selected;const result=await persist('set_patient_status',{patient_id:p.patient_id,status:$('closureStatus').value,reason,event_id:crypto.randomUUID()});p.status=result.patient.status;status('Patient closed.');$('summary').textContent=p.name+' · '+p.status;updateClosure();await loadChart(p)}catch(e){status(e.message)}finally{busy=false;directory()}};
const labels={pps:'PPS (%)',fast:'FAST',nyha:'NYHA',weight_lb:'Weight (lb)',mac_cm:'MAC (cm)',adl_dependence:'Dependent ADLs'};
const describeMetrics=(m={})=>Object.entries(m).map(([k,v])=>(labels[k]||k)+': '+v).join(' · ')||'No structured measures recorded';
function describeComparison(m={},date){const text=Object.entries(m).map(([k,v])=>(labels[k]||k)+': '+v.previous+' → '+v.current+(v.percent!==undefined?' ('+v.percent+'%)':'')).join(' · ');return text?(date?date+' · ':'')+text:'No comparable measures'}
function paragraph(value){const p=document.createElement('p');p.textContent=value;return p}
function workRow(w,patientName=''){
 const div=document.createElement('div');const complete=w.status==='complete';
 div.append(paragraph((patientName?patientName+' · ':'')+w.due_date+' · '+w.category+' · '+(complete?'Complete':w.due_date<localDay()?'Past team target':'Open')+(w.note?' · '+w.note:'')));
 if(!complete){const b=document.createElement('button');b.textContent='Mark '+w.category+' complete';b.onclick=async()=>{if(busy)return;busy=true;b.disabled=true;
 try{await persist('complete_work',{patient_id:w.patient_id,work_id:w.work_id});status('Team target completed.');if(workspaceMode==='admin')await renderDashboard();else await loadChart(selected)}
 catch(e){status(e.message);b.disabled=false}finally{busy=false}};div.append(b)}
 return div;
}
function prognosisDetails(p){
 const e=p.prognosis||{},d=document.createElement('details'),s=document.createElement('summary');
 const observation=e.observation, review=e.review, prefix=!observation?'No open clinician observation':review?(review.decision==='confirmed'?'Concern confirmed by clinician':'Concern dismissed by clinician'):'Clinician review requested';
 s.textContent=p.name+' · '+prefix;d.append(s,paragraph('Latest recorded clinical encounter: '+(e.latest_date||'None')+'. This is not a mortality prediction or a visit recommendation.'));
 if(e.signals?.length){
   const ul=document.createElement('ul');for(const change of e.signals){const li=document.createElement('li');li.textContent=labels[change.metric]+': '+change.previous+' ('+change.previous_date+') → '+change.current+' ('+change.current_date+')';ul.append(li)}d.append(ul);
 }else d.append(paragraph('Not enough paired measurements to show a trend.'));
 if(observation)d.append(paragraph(observation.assessment_date+' · '+(observation.prognosis_observation==='concern'?'Possible end-of-life transition':'Change in condition')+': '+observation.prognosis_reason));
 if(review)d.append(paragraph('Reviewed '+review.created_at+' · '+review.note));
 if(observation&&!review){
  const form=document.createElement('form'),label=document.createElement('label'),decision=document.createElement('select'),reason=document.createElement('textarea'), button=document.createElement('button');
  for(const [v,t] of [['','Select outcome'],['confirmed','Confirm concern'],['dismissed','Dismiss concern']]){const o=document.createElement('option');o.value=v;o.textContent=t;decision.append(o)}
  label.textContent='Clinician judgment';decision.required=true;label.append(decision);
  const reasonLabel=document.createElement('label');reasonLabel.textContent='Review rationale';reason.required=true;reason.maxLength=1000;reasonLabel.append(reason);button.textContent='Save prognosis review';
  form.append(label,reasonLabel,button);d.append(form);
  form.onsubmit=async ev=>{ev.preventDefault();if(busy)return;busy=true;button.disabled=true;
   try{await persist('review_prognosis',{patient_id:p.patient_id,visit_id:observation.visit_id,decision:decision.value,note:reason.value});await renderDashboard();status('Prognosis review saved.')}
   catch(err){status(err.message);button.disabled=false}finally{busy=false}};
 }
 return d;
}
function coverageLine(w){
 const state=w.documented_days>=w.target_days?'Target met':w.through_date<localDay()?'Review documentation gap':'Window open';
 return w.from_date+' to '+w.through_date+' · '+w.documented_days+'/'+w.target_days+' distinct nursing documentation days · '+state;
}
let cachedDashboard=null;
async function renderDashboard(refresh=true){
 try{
 const result=refresh||!cachedDashboard ? await persist('command_center') : cachedDashboard;cachedDashboard=result;
 const box=$('dashboard');box.replaceChildren();const active=result.patients.filter(p=>p.status==='active');
 const query=$('adminSearch').value.trim().toLowerCase(),statusFilter=$('adminStatus').value,period=Number($('adminPeriod').value);
 const visible=result.patients.filter(p=>(statusFilter==='all'||p.status===statusFilter)&&(!period||period===p.benefit_period)&&[p.name,p.diagnosis,p.clinician,p.location].join(' ').toLowerCase().includes(query));
 const ids=new Set(visible.map(p=>p.patient_id));
 box.append(paragraph('Active census: '+active.length+' · SIA and HVLDL calculations disabled in this build.'));
 const heading=document.createElement('h3');heading.textContent='Prognosis review';box.append(heading);
 const sorted=active.filter(p=>ids.has(p.patient_id)).sort((a,b)=>Number(Boolean(b.prognosis?.observation&&!b.prognosis.review))-Number(Boolean(a.prognosis?.observation&&!a.prognosis.review)));
 for(const p of sorted)box.append(prognosisDetails(p));if(!sorted.length)box.append(paragraph('No active fictional patients match the filters.'));
 const h=document.createElement('h3');h.textContent='Team targets';box.append(h);
 for(const w of (result.work_items||[]).filter(w=>ids.has(w.patient_id)).sort((a,b)=>a.due_date.localeCompare(b.due_date)))box.append(workRow(w,result.patients.find(p=>p.patient_id===w.patient_id)?.name));
 if(!result.work_items?.length)box.append(paragraph('No team targets yet. Add one in a patient chart.'));
 const census=document.createElement('h3');census.textContent='Census and encounter history';box.append(census);
 for(const p of visible){const d=document.createElement('details'),h=document.createElement('summary');h.textContent=p.name+' · '+p.status+' · '+p.diagnosis;d.append(h,paragraph('Last encounter: '+(p.last_visit||'Not recorded')+' · Benefit period: '+(p.benefit_period||'Unknown')),paragraph('IDG: '+(p.last_idg||'Not recorded')+' · Face-to-face: '+(p.last_f2f||'Not recorded')));for(const point of [...p.trajectory].reverse())d.append(paragraph(point.date+' · '+describeMetrics(point.metrics)));for(const coverage of p.coverage||[])d.append(paragraph(coverageLine(coverage)));box.append(d)}
 }catch(e){status(e.message)}
}
$('commandCenter').onclick=()=>{if(!busy)renderDashboard()};
for(const id of ['adminSearch','adminStatus','adminPeriod'])$(id).oninput=()=>{if(cachedDashboard&&!busy)renderDashboard(false)};
for(const [id,action,make] of [
 ['benefitForm','save_benefit_plan',()=>({change_id:crypto.randomUUID(),period:Number($('planPeriod').value),start:$('periodStart').value,end:$('periodEnd').value,note:$('periodNote').value})],
 ['coverageForm','save_coverage_plan',()=>({plan_id:crypto.randomUUID(),from_date:$('coverageStart').value,through_date:$('coverageEnd').value,target_days:Number($('coverageTarget').value)})]
]){
 $(id).onsubmit=async e=>{e.preventDefault();if(busy||!selected)return;busy=true;try{await persist(action,{patient_id:selected.patient_id,...make()});$(id).reset();await loadChart(selected);status('Target details saved.')}catch(err){status(err.message)}finally{busy=false}};
}

$('scheduleForm').onsubmit=async e=>{e.preventDefault();if(busy||!selected)return;busy=true;
 try{await persist('schedule_work',{patient_id:selected.patient_id,work_id:crypto.randomUUID(),category:$('workCategory').value,due_date:$('workDue').value,note:$('workNote').value});$('scheduleForm').reset();await loadChart(selected);status('Team target added.')}
 catch(err){status(err.message)}finally{busy=false;directory()}};
function switchWorkspace(mode){if(busy)return;workspaceMode=mode;
 for(const b of $('workspaces').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.page===mode));
 $('chartLayout').hidden=!workflow[mode];$('adminView').hidden=mode!=='admin';$('libraryView').hidden=mode!=='library';
 if(workflow[mode]&&selected){$('workspaceHint').textContent=workflow[mode][0];if(workflow[mode][1]&&$('visitType').value!==workflow[mode][1]){$('visitType').value=workflow[mode][1];$('visitType').onchange();$('result').replaceChildren()}}
 if(mode==='admin'&&$('confirmSynthetic').checked)renderDashboard();
}
for(const b of $('workspaces').querySelectorAll('button'))b.onclick=()=>switchWorkspace(b.dataset.page);
switchWorkspace('nursing');

let recording=null,stream=null,playingURL=null,speech=null,voiceEpoch=0,voiceTimer=null,audioBlob=null;
function stopVoice(){clearTimeout(voiceTimer);voiceTimer=null;if(recording?.state==='recording')recording.stop();stream?.getTracks().forEach(t=>t.stop());stream=null;speech?.abort();speech=null;$('stopAudio').disabled=true;$('recordAudio').disabled=false;$('localTranscribe').disabled=false}
function resetVoice(){voiceEpoch++;stopVoice();audioBlob=null;$('providerAudio').hidden=true;$('providerSend').checked=false;if(playingURL){URL.revokeObjectURL(playingURL);playingURL=null}$('audioPreview').removeAttribute('src');$('audioPreview').hidden=true;$('transcript').value='';$('voiceStatus').textContent=''}
const canDictate=()=>selected&&$('confirmSynthetic').checked&&$('confirm').checked&&!['deceased','discharged'].includes(selected.status);
const sayVoice=t=>$('voiceStatus').textContent=t;
$('recordAudio').onclick=async()=>{
 if(!canDictate()){sayVoice('Confirm fictional data for this encounter first.');return}
 if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){sayVoice('Recording is unavailable in this browser. You can type or use the mock transcript.');return}
 const epoch=voiceEpoch;try{
 $('recordAudio').disabled=true;$('localTranscribe').disabled=true;
 const media=await navigator.mediaDevices.getUserMedia({audio:true});if(epoch!==voiceEpoch){media.getTracks().forEach(t=>t.stop());return}
 stream=media;recording=new MediaRecorder(stream);const chunks=[];
 recording.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
 recording.onstop=()=>{if(epoch!==voiceEpoch||!chunks.length)return;if(playingURL)URL.revokeObjectURL(playingURL);
 audioBlob=new Blob(chunks,{type:chunks[0].type});playingURL=URL.createObjectURL(audioBlob);$('audioPreview').src=playingURL;$('audioPreview').hidden=false;sayVoice('Recording stays on this page unless you explicitly send it.');
 persist('capabilities').then(c=>{if(epoch===voiceEpoch&&c.provider_transcription)$('providerAudio').hidden=false}).catch(()=>{});
 };
 recording.start();voiceTimer=setTimeout(stopVoice,120000);$('stopAudio').disabled=false;sayVoice('Recording fictional audio…');
 }catch(e){stopVoice();sayVoice('Could not start the microphone. Check browser permissions.')}
};
$('stopAudio').onclick=()=>stopVoice();
$('providerTranscribe').onclick=async()=>{
 if(!canDictate()||!audioBlob||!$('providerSend').checked){sayVoice('Confirm this fictional recording may be sent first.');return}
 if(audioBlob.size>800000){sayVoice('Recording is too large for this development build. Record a shorter clip.');return}
 const epoch=voiceEpoch;$('providerTranscribe').disabled=true;
 try{
 const audio64=await new Promise((resolve,reject)=>{const read=new FileReader();read.onload=()=>resolve(String(read.result).split(',')[1]);read.onerror=reject;read.readAsDataURL(audioBlob)});
 if(epoch!==voiceEpoch||!canDictate()||!$('providerSend').checked)return;
 const result=await persist('transcribe_audio',{audio_b64:audio64,content_type:audioBlob.type.split(';')[0],external_audio_consent:true});
 if(epoch===voiceEpoch){$('transcript').value=result.transcript||'';$('providerSend').checked=false;sayVoice('Review and correct the provider transcript before inserting.')}
 }catch(e){if(epoch===voiceEpoch)sayVoice(e.message||'Provider transcription did not complete.')}
 finally{$('providerTranscribe').disabled=false}
};

$('localTranscribe').onclick=async()=>{
 if(!canDictate()){sayVoice('Confirm fictional data for this encounter first.');return}
 const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(typeof Recognition?.available!=='function'||!('processLocally' in Recognition.prototype)){sayVoice('On-device speech recognition is not supported here. Nothing was sent to a remote service.');return}
 const epoch=voiceEpoch, options={langs:['en-US'],processLocally:true};
 try{
 if(await Recognition.available(options)!=='available'){sayVoice('An installed English on-device speech pack is required.');return}
 if(epoch!==voiceEpoch||!canDictate())return;
 const recognition=new Recognition();speech=recognition;recognition.lang='en-US';recognition.processLocally=true;recognition.continuous=true;
 recognition.onresult=e=>{if(epoch!==voiceEpoch)return;for(let i=e.resultIndex;i<e.results.length;i++){if(e.results[i].isFinal)$('transcript').value+=e.results[i][0].transcript+' ';}};
 recognition.onerror=()=>{if(epoch===voiceEpoch)sayVoice('On-device transcription stopped. Review any captured text.')};
 recognition.onend=()=>{if(epoch!==voiceEpoch)return;speech=null;$('stopAudio').disabled=true;$('recordAudio').disabled=false;$('localTranscribe').disabled=false;};
 recognition.start();voiceTimer=setTimeout(stopVoice,120000);$('stopAudio').disabled=false;$('recordAudio').disabled=true;$('localTranscribe').disabled=true;sayVoice('Transcribing locally. Review the text before inserting.');
 }catch(e){stopVoice();sayVoice('On-device transcription could not start.')}
};
$('mockTranscribe').onclick=()=>{if(!canDictate()){sayVoice('Confirm fictional data for this encounter first.');return}$('transcript').value='Fictional patient reports no new symptoms. Caregiver reports intake unchanged.';sayVoice('Mock transcription generated. Review before inserting.')};
$('insertTranscript').onclick=()=>{if(!canDictate()||busy)return;const t=$('transcript').value.trim();if(t){$('assessment').value+=($('assessment').value?'\n':'')+'Clinician-reviewed dictation: '+t;sayVoice('Reviewed text inserted into the assessment.')}};
window.addEventListener('pagehide',resetVoice);
