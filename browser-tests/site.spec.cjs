const {test,expect}=require('@playwright/test');
test.beforeEach(async({page,request})=>{
 await request.post('/mock-reset');
 page.on('pageerror',e=>{throw e});
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.hostname==='127.0.0.1')return route.continue();
  if(u.hostname.endsWith('.amazoncognito.com')&&u.pathname==='/oauth2/token')return route.fulfill({json:{access_token:'synthetic-only',expires_in:3600},headers:{'access-control-allow-origin':'*'}});
  if(u.hostname.endsWith('.amazonaws.com')&&u.pathname==='/review'){
    const response=await request.post('/mock-review',{data:route.request().postDataJSON()});
    return route.fulfill({status:response.status(),json:await response.json(),headers:{'access-control-allow-origin':'*'}});
  }
  return route.abort('blockedbyclient');
 });
 await page.addInitScript(()=>{if(location.search.includes('code=mock'))sessionStorage.setItem('sh-pkce',JSON.stringify({state:'test',verifier:'mock'}))});
 await page.goto('/?code=mock&state=test');
});
async function signIn(page){
 await page.locator('#confirmSynthetic').check();
 await expect(page.locator('#status')).toHaveText('Patient directory loaded.');
}
async function newPatient(page){
 await page.getByLabel('Fictional patient label').fill('Fictional Patient A');
 await page.getByLabel('Age',{exact:true}).fill('83');
 await page.getByLabel('Primary diagnosis').fill('Alzheimer disease');
 await page.getByLabel('Comorbidities').fill('COPD');
 await page.getByRole('button',{name:'Save patient profile'}).click();
 await expect(page.getByRole('heading',{name:'Fictional Patient A',exact:true})).toBeVisible();
 await expect(page.locator('#visitType')).toHaveValue('Admission');
}
test('save, resume, review and finalize a fictional admission; triage the prognosis observation',async({page})=>{
 await signIn(page);await newPatient(page);
 await page.locator('#assessment').fill('Fictional assessment; caregiver reports a change in intake.');
 await page.getByRole('button',{name:'Save unfinished draft'}).click();
 await expect(page.locator('#status')).toHaveText('Draft saved.');
 await page.getByText('Chart history, drafts and team targets',{exact:true}).click();
 await page.getByText(/Admission · draft/).click();
 await page.getByRole('button',{name:'Resume draft'}).click();
 await expect(page.locator('#assessment')).toHaveValue(/change in intake/);
 await page.locator('#confirm').check();
 await page.getByRole('button',{name:'Review assessment'}).click();
 await expect(page.getByText('Follow-up questions',{exact:true})).toBeVisible();
 await page.locator('#fast').selectOption('7C');
 await page.locator('#pps').selectOption('40');
 await page.getByText('Prognosis observation · clinician input').click();
 await page.locator('#prognosisObservation').selectOption('concern');
 await page.locator('#prognosisReason').fill('Fictional clinician documented reduced intake and new change in alertness.');
 await page.getByRole('button',{name:'Review assessment'}).click();
 await page.getByLabel('Clinician-approved narrative').fill('Clinician-approved fictional narrative.');
 await page.getByRole('button',{name:'Confirm and finalize assessment'}).click();
 await expect(page.locator('#status')).toHaveText('Finalized assessment saved.');
 await page.getByRole('button',{name:'Command center',exact:true}).click();
 await page.getByText('Fictional Patient A · Clinician review requested').click();
 await expect(page.getByText(/new change in alertness/)).toBeVisible();
 await page.getByLabel('Clinician judgment').selectOption('confirmed');
 await page.getByLabel('Review rationale').fill('Fictional review completed by the nurse.');
 await page.getByRole('button',{name:'Save prognosis review'}).click();
 await expect(page.getByText('Fictional Patient A · Concern confirmed by clinician')).toBeVisible();
 await page.getByText('Fictional Patient A · Concern confirmed by clinician').click();
 if(process.env.SEVEN_HILLS_SCREENSHOT && page.viewportSize().width<600)
   await page.screenshot({path:'dist/seven-hills-prognosis-preview.png',fullPage:true});
});
test('separate workspaces, manual team targets and local mock dictation',async({page})=>{
 await signIn(page);await newPatient(page);
 await page.getByRole('button',{name:'NP face-to-face',exact:true}).click();
 await expect(page.locator('#visitType')).toHaveValue('Face-to-face');
 await page.getByRole('button',{name:'Physician CTI',exact:true}).click();
 await expect(page.locator('#visitType')).toHaveValue('CTI evidence summary');
 await page.getByRole('button',{name:'IDG',exact:true}).click();
 await expect(page.locator('#visitType')).toHaveValue('IDG');
 await page.getByText('Chart history, drafts and team targets',{exact:true}).click();
 await page.getByLabel('Team target date').fill('2026-12-20');
 await page.getByRole('button',{name:'Add team target'}).click();
 await expect(page.getByText(/2026-12-20 · IDG/)).toBeVisible();
 await page.getByRole('button',{name:'Mark IDG complete'}).click();
 await expect(page.getByText('2026-12-20 · IDG · Complete')).toBeVisible();
 await page.getByText('Record benefit period dates',{exact:true}).click();
 await page.getByLabel('Period number').fill('2');
 await page.getByLabel('Period start').fill('2026-12-01');
 await page.getByLabel('Period end').fill('2027-01-20');
 await page.getByRole('button',{name:'Record period dates'}).click();
 await expect(page.getByText(/Recorded period 2: 2026-12-01 to 2027-01-20/)).toBeVisible();
 await page.getByText('Set documented nursing coverage target',{exact:true}).click();
 await page.getByLabel('Coverage start').fill('2026-12-01');
 await page.getByLabel('Coverage end').fill('2026-12-15');
 await page.getByLabel('Target documentation days').fill('2');
 await page.getByRole('button',{name:'Add coverage target'}).click();
 await expect(page.getByText(/0\/2 distinct nursing documentation days/)).toBeVisible();
 await page.getByText('Fictional dictation',{exact:true}).click();
 await page.locator('#confirm').check();
 await page.getByRole('button',{name:'Generate synthetic transcript'}).click();
 await page.getByRole('button',{name:'Insert reviewed text'}).click();
 await expect(page.locator('#assessment')).toHaveValue(/Clinician-reviewed dictation/);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual((page.viewportSize()).width);
});
