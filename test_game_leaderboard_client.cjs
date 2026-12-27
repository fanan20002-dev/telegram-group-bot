const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function element(tag){
 return {tag,children:[],hidden:true,open:false,events:{},append(...children){this.children.push(...children)},replaceChildren(){this.children=[]},setAttribute(){},addEventListener(k,fn){this.events[k]=fn},
  showModal(){this.open=true},close(){this.open=false;this.events.close?.()},focus(){this.focused=true}};
}
(async()=>{
 const button=element('button'),body=element('body');
 let result={ok:true,json:async()=>({rows:[{name:'<img onerror=no>',wins:1,title:'متميز',points:3}],mine:{points:3,title:'متميز'}})}, seen;
 const window={Telegram:{WebApp:{initData:'signed-init'}}};
 const ctx={window, document:{body,querySelector:()=>button,createElement:element},AbortController,Intl,setTimeout,clearTimeout,
 fetch:async (url,params)=>{seen={url,params};return result}};
 vm.runInNewContext(fs.readFileSync('arena_leaderboard.js','utf8'),ctx);
 const ui=window.GameLeaderboard,dialog=body.children[0],room='a12bcdefghijk';
 ui.show({groupLeaderboard:1},room);assert.equal(button.hidden,true);
 ui.show({groupLeaderboard:true,privateSolo:true},room);assert.equal(button.hidden,true);
 ui.show({groupLeaderboard:true},'../bad');assert.equal(button.hidden,true);
 ui.show({groupLeaderboard:true},room);assert.equal(button.hidden,false);
 await button.onclick();
 assert.equal(seen.url,'/api/arena');
 assert.equal(seen.params.headers['X-Telegram-Init-Data'],'signed-init');
 assert.deepEqual(JSON.parse(seen.params.body),{room,action:'leaderboard'});
 assert.equal(dialog.children[4].children[0].children[0].children[0].textContent,'<img onerror=no>');
 assert.match(dialog.children[2].textContent,/متميز/);
 dialog.close();assert.equal(button.focused,true);
 result={ok:false};await button.onclick();assert.match(dialog.children[3].textContent,/تعذّر/);
 ui.show(null);assert.equal(dialog.open,false);assert.equal(button.hidden,true);
 for(const filename of ['arena','bank','carrom','pool','color_control']){
  assert.match(fs.readFileSync(filename+'.html','utf8'),/data-group-leaderboard hidden/);
  assert.match(fs.readFileSync(filename+'.js','utf8'),/GameLeaderboard\?\.show\(s/);
 }
 console.log('PASS group-only visibility, signed scores request, safe name text, errors, modal exit, five clients');
})().catch(e=>{console.error(e);process.exitCode=1});
