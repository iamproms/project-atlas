const {chromium}=require('playwright');
const assert=require('node:assert/strict');
if (process.env.VITE_API_URL !== "http://127.0.0.1:8013" || process.env.OWNER_EMAIL !== "atlas@example.com") throw Error("Run through the disposable browser test script");
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 const p=await browser.newPage({viewport:{width:1440,height:900},colorScheme:'light'});
 p.setDefaultTimeout(6000);
 p.on('pageerror',err=>console.log(err.message));
 p.on('response',r=>{if(r.status()>=400)console.log(r.status(),new URL(r.url()).pathname)});
 await p.route('https://**',route=>route.abort());
 const password=crypto.randomUUID();
 const signup=await p.request.post(process.env.VITE_API_URL+'/auth/register',{headers:{'setup-key':process.env.OWNER_SETUP_KEY},data:{email:process.env.OWNER_EMAIL,password,full_name:'Atlas Test'}});
 assert.equal(signup.status(),201);
 try {
 const button=name=>p.getByRole('button',{name,exact:true}).first().click();
 const link=name=>p.getByRole('link',{name,exact:true}).first().click();
 const field=(name,value)=>p.getByLabel(name,{exact:true}).first().fill(value);
 await p.goto('http://127.0.0.1:5176');
 await p.locator('input[type=email]').fill(process.env.OWNER_EMAIL);
 await p.locator('input[type=password]').fill(password);
 await p.locator('button[type=submit]').click();
 await link('Add a routine');
 await field('Routine name','Morning walk');
 await button('Save schedule');
 await p.getByText('Morning walk').waitFor();
 await link('Today');
 await button('Morning walk');
 await p.getByText('1 of 1 completed').waitFor();
 await button('Morning walk');
 await p.getByText('0 of 1 completed').waitFor();
 await button('Mark missed');
 await p.getByText('Missed · Undo').waitFor();
 await button('Morning walk');
 await p.getByText('1 of 1 completed').waitFor();
 await link('Finance');
 await field('Account name','OPay');
 await field('Opening balance (₦)','0');
 await button('Save account');
 await field('Amount (₦)','1500.05');
 await field('Description (optional)','Lunch');
 await button('Save expense');
 await p.getByText('Lunch').waitFor();
 await p.getByText('₦1,500.05').first().waitFor();
 await p.reload();
 await p.getByText('Lunch').waitFor();
 await button('Add account');
 await field('Account name','Kuda');
 await field('Opening balance (₦)','0');
 await button('Save account');
 await button('income');
 await field('Amount (₦)','7000');
 await p.getByLabel('Received in').selectOption({label:'Kuda'});
 await p.getByLabel('Category',{exact:true}).selectOption({label:'Gifts'});
 await button('Save income');
 await p.getByText('₦5,499.95').first().waitFor();
 await button('transfer');
 await field('Amount (₦)','3000');
 await field('Transfer fee (₦, optional)','10');
 await button('Save transfer');
 await p.getByText('₦5,489.95').first().waitFor();
 await p.getByText('₦3,990.00').first().waitFor();
 await p.getByText('₦1,499.95').first().waitFor();
 await button('expense');
 assert.equal(await p.getByLabel('Payment account').locator('option:checked').innerText(),'OPay');
 await button('income');
 assert.equal(await p.getByLabel('Category',{exact:true}).inputValue(),'Gifts');
 for(const width of [1440,850,390]){
    await p.setViewportSize({width,height:850});
    await p.waitForTimeout(200);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 await p.setViewportSize({width:1440,height:900});
 await link('Review');
 await p.getByText('1 of 1 completed').waitFor();
 const dl=p.waitForEvent('download');
 await button('Download records');
 const json=JSON.parse(require('fs').readFileSync(await (await dl).path()));
 assert.equal(json.ledger_entries.find(r=>r.description==="Lunch").amount_kobo,150005);
 assert.equal(json.routine_occurrences[0].state,'completed');
 await link('Today');
 await p.getByText('1 of 1 completed').waitFor();
 for(const width of [1440,850,390]){
 await p.setViewportSize({width,height:850});
 await p.waitForTimeout(300);
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 console.log('Browser checks passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exit(1)})
