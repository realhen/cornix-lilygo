// Exercise the published bundle first, then drive the same UI with a disposable flash.
import {chromium} from 'playwright-core';
import {createServer} from 'node:http';
import {readFileSync as read} from 'node:fs';
import {build} from 'esbuild';
import assert from 'node:assert/strict';
import {identity,ID,SIZE} from './core.mjs';

const dir='docs/update/';
const pages={'/':read('docs/index.html'),'/update/':read(dir+'index.html'),'/update/installer.js':read(dir+'installer.js')};
const server=createServer((req,res)=>{
  if(!pages[req.url]){res.writeHead(404);res.end();return;}
  res.setHeader('Content-Type',req.url.endsWith('.js')?'text/javascript':'text/html; charset=utf-8');
  res.end(pages[req.url]);
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const base='http://127.0.0.1:'+server.address().port;
const browser=await chromium.launch({executablePath:process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
try {
  const page=await browser.newPage({acceptDownloads:true});
  page.setDefaultTimeout(20000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',d=>d.accept());
  for(const width of [390,1180]) {
    await page.setViewportSize({width,height:920});
    await page.goto(base+'/');
    await page.getByRole('link',{name:'Firmware'}).click();
    await page.waitForFunction(()=>document.querySelector('#state').textContent==='Ready to connect.');
    assert(await page.locator('#connect').isEnabled());
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  if(process.env.CAPTURE)await page.screenshot({path:process.env.CAPTURE});
  console.log('PASS real Pages dashboard link, bundled driver, release checks and CSP on mobile and desktop');

  const dist='dist/secure-templates/';
  const bytes=new Uint8Array(SIZE).fill(255);
  bytes.set(read(dist+'receiver/esp32-rmk-dongle.inspect.bin'));
  const addresses=crypto.getRandomValues(new Uint8Array(18));
  for(const i of [5,11,17])addresses[i]|=192;
  bytes.set(identity(addresses,[0,1].map(i=>new Uint8Array([67,51,88,i,...crypto.getRandomValues(new Uint8Array(32))]))),ID);
  const legacy=!!process.env.SYNTHETIC_PR9;
  if(legacy)bytes.set(read(process.env.SYNTHETIC_PR9));
  const stub=`import {sha} from './core.mjs';
    import app from './app.img';
    import manifest from './release.json';
    export async function connect(){
      const data=Uint8Array.from(atob(window.fixture),x=>x.charCodeAt(0));
      if(!window.legacy){
      const modified=data.subarray(65536,65536+app.length);
      modified[200]^=4;modified[modified.length-33]^=4;
      modified.set(new Uint8Array(await crypto.subtle.digest('SHA-256',modified.slice(0,-32))),modified.length-32);
      manifest.known.push(await sha(modified));
      }
      window.writes=[];
      return {mac:async()=>'02:00:00:00:00:01',close:async()=>{},
        read:async(i,n)=>data.slice(i,i+n),write:async(i,a)=>{window.writes.push(i);data.set(a,i)}};
    }`;
  const result=await build({entryPoints:['installer/ui.mjs'],bundle:true,write:false,
    plugins:[{name:'fake',setup(b){
      b.onLoad({filter:/serial\.mjs$/},()=>({contents:stub,resolveDir:process.cwd()+'/installer'}));
      b.onResolve({filter:/\.img$/},args=>{
        const name=args.path.slice(2,-4);
        return {path:process.cwd()+'/'+dist+(['left','right'].includes(name)?'halves/cornix-'+name:'receiver/esp32-rmk-dongle.'+name)+'.bin'};
      });
      b.onResolve({filter:/release\.json$/},()=>({path:process.cwd()+'/'+dir+'manifest.json'}));
      b.onLoad({filter:/\.bin$/},args=>({contents:read(args.path),loader:'binary'}));
    }}]});
  pages['/update/installer.js']=result.outputFiles[0].contents;
  const hash=Buffer.from(await crypto.subtle.digest('SHA-256',pages['/update/installer.js'])).toString('base64');
  pages['/update/']=pages['/update/'].toString().replaceAll(/sha256-[A-Za-z0-9+/=]+/g,'sha256-'+hash);
  await page.reload();
  await page.evaluate(flag=>window.legacy=flag,legacy);
  await page.evaluate(b=>window.fixture=b,Buffer.from(bytes).toString('base64'));
  await page.click('#connect');
  await page.waitForSelector('#backup');
  if(legacy)assert.equal(await page.textContent('#mode'),'One-time migration');
  if(legacy && process.env.MIGRATION_CAPTURE)await page.screenshot({path:process.env.MIGRATION_CAPTURE,fullPage:true});
  assert(await page.isDisabled('#install'));
  await page.fill('#pass','test-backup-1234');
  const download=async sel=>(await Promise.all([page.waitForEvent('download'),page.click(sel)]))[0];
  const file=await (await download('#backup')).path();
  const select=async sel=>{
    const [chooser]=await Promise.all([page.waitForEvent('filechooser'),page.click(sel)]);
    await chooser.setFiles(file);
  };
  await select('#verify');
  await page.click('#install');
  await page.waitForSelector('#halves');
  assert.deepEqual(await page.evaluate(()=>window.writes),legacy?[ID,32768,65536]:[65536]);
  await page.click('#halves summary');
  for(const side of ['left','right'])assert((await download('#'+side)).suggestedFilename().includes(side));
  await page.fill('#pass','test-backup-1234');
  await page.click('#restorePanel summary');
  await select('#load');
  await page.click('#restore');
  await page.waitForFunction(()=>document.querySelector('#state').textContent.startsWith('Firmware restored'));
  assert.deepEqual(await page.evaluate(()=>window.writes),legacy?[ID,32768,65536,65536,32768]:[65536,65536]);
  assert.deepEqual(errors,[]);
  console.log(legacy?"PR 9 migration":"Routine app update",'PASS simulated USB, encrypted download and reselect, update, both UF2 downloads and rollback');
} finally {
  await browser.close();
  server.close();
}
