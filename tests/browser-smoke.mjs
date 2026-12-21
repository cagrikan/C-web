#!/usr/bin/env node
// Real Chromium responsive and gallery smoke checks. Localhost only; no email sent.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { dirname, resolve, sep, extname, join } from 'node:path';
import puppeteer from 'puppeteer-core';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const outdir=join(root,'browser-smoke-artifacts');
await mkdir(outdir,{recursive:true});
const chrome=['google-chrome','google-chrome-stable','chromium','chromium-browser']
  .map(name=>spawnSync('which',[name],{encoding:'utf8'}))
  .find(x=>x.status===0)?.stdout.trim();
assert.ok(chrome,'Chrome/Chromium is not installed. Browser results cannot be claimed.');
const mime={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8',
  '.js':'text/javascript; charset=utf-8','.png':'image/png','.jpg':'image/jpeg',
  '.jpeg':'image/jpeg','.svg':'image/svg+xml','.txt':'text/plain; charset=utf-8',
  '.pdf':'application/pdf'};
const server=createServer(async(req,res)=>{
  try{
    const url=new URL(req.url,'http://127.0.0.1');
    const path=resolve(root,'.'+decodeURIComponent(url.pathname));
    if(!(path===root||path.startsWith(root+sep)))throw Error('invalid path');
    const data=await readFile(path);
    res.writeHead(200,{'Content-Type':mime[extname(path)]||'application/octet-stream',
      'Content-Length':data.length,'Cache-Control':'no-store'});
    res.end(data);
  }catch(_e){res.writeHead(404);res.end('Not found');}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const port=server.address().port;
const cases=[
  ['index.html',390],['index_en.html',390],
  ['fractional-cto-danismanligi.html',390],['fractional-cto-advisory.html',390],
  ['yonetici-teknoloji-danismanligi.html',390],
  ['yapay-zeka-gorunurlugu-ve-yonetisimi.html',390],
  ['koleksiyon.html',390],['collection.html',390],
  ['index.html',1440],['index_en.html',1440],
  ['fractional-cto-danismanligi.html',1440],['fractional-cto-advisory.html',1440],
  ['koleksiyon.html',1440],['collection.html',1440]
];
const errors=[],results=[];
let browser;
try{
  browser=await puppeteer.launch({executablePath:chrome,headless:true,
    args:['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking']});
  for(const [path,width] of cases){
    const id=path.replace('.html','')+'-'+width,images=new Map();
    const page=await browser.newPage();
    try{
      await page.setViewport({width,height:900,deviceScaleFactor:1});
      await page.setRequestInterception(true);
      page.on('request',request=>{
        const u=request.url();
        if(u.startsWith('http://127.0.0.1:'+port+'/')||u.startsWith('data:'))request.continue();
        else request.abort();
      });
      page.on('response',response=>{
        const u=response.url();
        if(u.includes('/assets/collection/')&&/\.(png|jpe?g)(?:$|\?)/i.test(u)){
          images.set(u,Number(response.headers()['content-length']||0));
        }
      });
      await page.goto('http://127.0.0.1:'+port+'/'+path,{waitUntil:'load',timeout:30000});
      await new Promise(resolve=>setTimeout(resolve,250));
      const info=await page.evaluate(()=>{
        const menu=document.querySelector('.nav-menu');
        const mailto=[...document.querySelectorAll('a[href^="mailto:"]')]
          .map(x=>x.getAttribute('href')).filter(x=>x.includes('subject='));
        const questions=[...document.querySelectorAll('.faq-item')].map(e=>({
          q:e.querySelector('h3')?.textContent.trim(),a:e.querySelector('p')?.textContent.trim()
        }));
        let faqs=[];
        for(const e of document.querySelectorAll('script[type="application/ld+json"]')){
          try{
            const graph=JSON.parse(e.textContent);
            const node=(graph['@graph']||[graph]).find(x=>x['@type']==='FAQPage');
            if(node)faqs=node.mainEntity;
          }catch(_error){}
        }
        const collectionImages=[...document.querySelectorAll('.collection-card img')];
        return {title:document.title,lang:document.documentElement.lang,
          viewport:window.innerWidth,scrollWidth:document.documentElement.scrollWidth,
          h1:document.querySelector('h1')?.textContent.trim()||null,
          langLink:document.querySelector('.lang-switch a')?.getAttribute('href')||null,
          mobileMenuOpen:menu?.open,
          mailto,
          faqVisible:questions.length,faqSchema:faqs.length,
          faqMatches:questions.length===faqs.length&&questions.every((q,i)=>
            q.q===faqs[i]?.name&&q.a===faqs[i]?.acceptedAnswer?.text),
          faqTiming:questions[2]?.a||'',
          gallery:{count:collectionImages.length,
            eager:collectionImages.filter(x=>x.loading==='eager').length,
            lazy:collectionImages.filter(x=>x.loading==='lazy').length,
            firstImagesLoaded:collectionImages.slice(0,2).every(x=>x.complete&&x.naturalWidth>0)}
        };
      });
      assert.ok(info.h1,id+': no h1');
      assert.ok(info.langLink,id+': missing language switch');
      assert.ok(info.scrollWidth<=width+2,id+': horizontal overflow '+info.scrollWidth+'/'+width);
      if(width===390)assert.equal(info.mobileMenuOpen,false,id+': mobile menu not collapsed');
      if(path.startsWith('fractional-cto-')){
        assert.equal(info.faqVisible,4,id+': FAQ count');
        if(process.env.CHECK_FRACTIONAL_CTO_CTA==='1')
          assert.ok(info.faqMatches,id+': visible FAQ differs from FAQPage JSON-LD');
        if(process.env.CHECK_FRACTIONAL_CTO_CTA==='1')
          assert.match(info.faqTiming,/iki haftanın|first two weeks/i,id+': two-week distinction missing');
      }
      if(process.env.CHECK_FRACTIONAL_CTO_CTA==='1'&&['index.html','index_en.html'].includes(path)){
        assert.equal(info.mailto.length,3,id+': main CTA count');
        const expected=path==='index.html'?'Fractional CTO tanışma görüşmesi':'Fractional CTO introductory call';
        for(const href of info.mailto){
          assert.ok(href.startsWith('mailto:mail@cagricakir.com.tr?subject='),id+': wrong mailbox');
          assert.equal(decodeURIComponent(href.split('?subject=')[1]),expected,id+': wrong subject');
        }
      }
      if(info.gallery.count){
        assert.equal(info.gallery.count,18,id+': collection card count');
        assert.ok(info.gallery.firstImagesLoaded,id+': first two collection images failed');
        if(process.env.CHECK_COLLECTION_LAZY==='1'){
          assert.equal(info.gallery.eager,2,id+': eager image count');
          assert.equal(info.gallery.lazy,16,id+': lazy image count');
        }
        info.gallery.initialRequestCount=images.size;
        info.gallery.initialSourceBytes=[...images.values()].reduce((a,b)=>a+b,0);
        await page.click('.collection-filter[data-filter="computing"]');
        const filtered=await page.evaluate(()=>({
          shown:[...document.querySelectorAll('.collection-card')].filter(x=>!x.hidden).length,
          pressed:document.querySelector('.collection-filter[data-filter="computing"]').getAttribute('aria-pressed')
        }));
        assert.ok(filtered.shown>0&&filtered.shown<18,id+': filter did not narrow results');
        assert.equal(filtered.pressed,'true',id+': wrong pressed state');
        await page.click('.collection-filter[data-filter="all"]');
        const reset=await page.evaluate(()=>[...document.querySelectorAll('.collection-card')].filter(x=>!x.hidden).length);
        assert.equal(reset,18,id+': reset filter failed');
        await page.evaluate(()=>document.querySelector('.collection-card:last-child')?.scrollIntoView());
        await new Promise(resolve=>setTimeout(resolve,900));
        info.gallery.afterScrollRequestCount=images.size;
        info.gallery.afterScrollSourceBytes=[...images.values()].reduce((a,b)=>a+b,0);
        const clipped=await page.$$eval('.collection-card .collection-photo img', nodes=>
          nodes.filter(img=>{
            const frame=img.parentElement.getBoundingClientRect();
            const photo=img.getBoundingClientRect();
            return Math.abs(frame.width-photo.width)>1 || Math.abs(frame.height-photo.height)>1 ||
              getComputedStyle(img).objectFit!=='contain';
          }).map(img=>img.getAttribute('src')));
        assert.deepEqual(clipped,[],id+': gallery images do not fit their frames');
        await page.evaluate(()=>window.scrollTo(0,0));
      }
      if(['index.html','index_en.html','fractional-cto-danismanligi.html',
        'fractional-cto-advisory.html','koleksiyon.html','collection.html'].includes(path)){
        await page.screenshot({path:join(outdir,id+'.png'),fullPage:false});
      }
      results.push({id,...info});
      console.log('PASS '+id+' width '+info.scrollWidth+'/'+width+
        (info.gallery.count?' gallery '+info.gallery.initialRequestCount+'->'+info.gallery.afterScrollRequestCount:''));
    }catch(e){
      errors.push(id+': '+String(e));console.error('FAIL '+id+': '+e);
    }finally{await page.close();}
  }
  for(const [home,privacy,width] of [['index.html','gizlilik.html',390],['index_en.html','privacy.html',1440]]){
    const id='analytics-'+privacy,context=await browser.createBrowserContext();
    try{
      const page=await context.newPage(),base='http://127.0.0.1:'+port+'/';
      let googleLoads=0;
      await page.setViewport({width,height:900});
      await page.setRequestInterception(true);
      page.on('request',request=>{
        const url=request.url();
        if(url.startsWith(base)||url.startsWith('data:'))return request.continue();
        if(url.startsWith('https://www.googletagmanager.com/gtag/js?')){
          googleLoads++;
          return request.respond({status:200,contentType:'application/javascript',body:'/* intercepted for smoke test */'});
        }
        return request.abort();
      });
      await page.goto(base+home,{waitUntil:'load'});
      assert.equal(await page.$('.consent-banner,.consent-manage,#analytics-preferences'),null);
      assert.equal(googleLoads,0);
      const footerLink='footer a[data-privacy-link]';
      assert.equal(await page.$eval(footerLink,link=>link.getAttribute('href')),privacy);
      await Promise.all([page.waitForNavigation(),page.click(footerLink)]);
      assert.ok(await page.$('#analytics-preferences:not([hidden])'));
      assert.equal(await page.$('.consent-banner,.consent-manage'),null);
      assert.equal(googleLoads,0);
      await page.click('#analytics-accept');
      await page.waitForFunction(()=>Array.from(window.dataLayer||[]).some(args=>args[0]==='event'&&args[1]==='page_view'));
      assert.equal(googleLoads,1);
      await page.click('#analytics-reject');
      assert.equal(await page.evaluate(()=>localStorage.getItem('cc_analytics_consent_v1')),'denied');
      await page.goto(base+home,{waitUntil:'load'});
      assert.equal(googleLoads,1);
      assert.equal(await page.$('.consent-banner,.consent-manage,#analytics-preferences'),null);
      results.push({id,width,googleLoads});
      console.log('PASS '+id+' opt-in and withdrawal without a banner');
    }catch(e){
      errors.push(id+': '+String(e));console.error('FAIL '+id+': '+e);
    }finally{await context.close();}
  }
}finally{
  if(browser)await browser.close();
  server.close();
  await writeFile(join(outdir,'report.json'),JSON.stringify({chrome,results,errors},null,2));
}
if(errors.length)process.exitCode=1;
