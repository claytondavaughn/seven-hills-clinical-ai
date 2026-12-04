const { defineConfig, devices } = require('@playwright/test');
module.exports=defineConfig({
 testDir:'browser-tests',workers:1,timeout:30000,
 projects:[
 {name:'desktop',use:{...devices['Desktop Chrome']}},
 {name:'mobile viewport',use:{...devices['Pixel 7']}}
 ],
 use:{baseURL:'http://127.0.0.1:8765',launchOptions:process.env.SEVEN_HILLS_CHROMIUM?{
  executablePath:process.env.SEVEN_HILLS_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}:{ }},
 webServer:{command:'python3 tests/browser_mock.py',url:'http://127.0.0.1:8765/health',reuseExistingServer:false},
});
