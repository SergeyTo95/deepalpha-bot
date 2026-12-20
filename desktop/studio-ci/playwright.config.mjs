import {defineConfig} from '@playwright/test';
import {mkdirSync} from 'node:fs';
mkdirSync('reports',{recursive:true});
const executablePath=process.env.VELIA_TEST_CHROMIUM_PATH;
export default defineConfig({
 testDir:'.',testMatch:'studio.spec.mjs',timeout:15000,workers:1,retries:0,
 reporter:[['line'],['junit',{outputFile:'reports/browser.xml'}]],
 use:{browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure',
  ...(executablePath?{launchOptions:{executablePath,args:['--no-sandbox','--no-zygote','--disable-gpu','--disable-software-rasterizer']}}:{})},
});
