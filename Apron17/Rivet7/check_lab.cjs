/* No visual output: assert that the embedded data is decodable and coincides
 * with the original endpoints at every material station and time sample. */
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
process.chdir(__dirname);
const src=fs.readFileSync(process.argv[2]||"Rivet7-Lab.html","utf-8");
const db=JSON.parse(src.split('type="application/json">')[1].split('</script>')[0]);
const js=src.split('<script>')[1].split('</script>')[0];
new vm.Script(js);
const funcs=js.slice(js.indexOf('async function inflate'),js.indexOf('function draw('));
const load=vm.runInNewContext(funcs+'\n loadTrack',{db,Uint8Array,Int16Array,Blob,Response,DecompressionStream,atob});
(async()=>{
 assert.equal(db.events.hero.filter(e=>e[1]==='section').length,9);
 assert.equal(Object.keys(db.cases).length,13);
 assert.equal(db.ts.hero.length,240);
 assert.equal(db.events.splice.filter(e=>e[6]).length,20);
 assert.equal(db.events.precision.filter(e=>e[1]==='section').length,7);
 assert.equal(db.events.intact.filter(e=>e[1]==='section').length,0);
 assert.equal(db.contacts.hero.length,240);
 assert.equal(db.contacts.hero.flat().length,1849);
 assert.deepEqual(db.gate.shape,[240,2,216,384]);
 assert.equal(db.gate.rows.length,240);
 const zlib=require('node:zlib'),crypto=require('node:crypto');
 const atlas=Buffer.from(db.optics.atlas,'base64');
 assert.equal(crypto.createHash('sha256').update(atlas).digest('hex'),db.optics.sha);
 assert(atlas.equals(fs.readFileSync('evidence/interface_atlas.jpg')));
 const optics=fs.readFileSync('evidence/interface.csv','utf8').trim().split(/\r?\n/);
 const fields=optics.shift().split(',');
 assert.equal(db.optics.samples.length,8);
 assert.deepEqual(db.optics.samples.map(r=>r[0]),[112,124,130,140,167,190,213,227]);
 for(const [j,r] of db.optics.samples.entries()){
   const values=optics[j].split(',').map(Number);
   assert(r.every((v,n)=>Math.abs(v-values[fields.indexOf(db.optics.fields[n])])<1.e-7))
 }
 const compressed=Buffer.from(db.gate.grid,'base64');
 assert.equal(crypto.createHash('sha256').update(compressed).digest('hex'),db.gate.sha);
 assert(compressed.equals(fs.readFileSync('evidence/coverage.grid')));
 const mask=zlib.inflateSync(compressed),nn=216*384;
 assert.equal(mask.length,nn*480);
 for(let i=0;i<240;i++){
   const r=db.gate.rows[i];
   assert.equal(r.length,12);assert(r.every(Number.isFinite));
   assert(Math.abs(r[3]-83.517696)<.001);
   assert(Math.abs(r[3]-r[4]-r[5]-r[6]-r[7])<.001);
   assert(r[9]>=0&&r[9]<=r[3]+.001);
   for(let j=0;j<2;j++){
     let sum=0,start=(2*i+j)*nn;
     for(let k=0;k<nn;k++)sum+=mask[start+k];
     assert(Math.abs(r[j]-sum/(255*nn))<.00001);
   }
 }
 assert.equal(db.gate.rows[50][2].toFixed(2),'3.14');
 assert.equal(db.gate.rows[50][7],0);
 assert.equal(db.gate.rows[50][9].toFixed(2),'83.52');
 assert.equal(db.gate.rows[100][11],15249);
 for(const k of ['hero','precision']){
   const glass=db.glass[k];
   assert.equal(glass.strikes.length,40);
   assert.equal(glass.strikes[21][1],98);
   for(let f=0;f<240;f++){
     const y=db.contacts[k][f].reduce((s,v)=>s+v[5],0);
     assert(Math.abs(y-db.ts[k][f][2])<0.00015);
     const intact=glass.strikes.filter(x=>x[1]>f+90).length;
     assert.equal(intact,glass.series[f][0]);assert.equal(intact,glass.panes[f].length);
     const [n,air,ground,area,seated]=glass.series[f];
     assert.equal(n*2576+air+ground+seated,103040);
     const v=glass.volume[f];
     assert(Math.abs(v[4]-glass.reference)<.000004);
     assert(Math.abs(v[0]+v[1]+v[2]+v[3]-v[4])<.000004);
     if(f===239)assert(Math.abs(v[5]/v[4]-.0316314)<.000001);
     assert.equal(glass.z[f].length,40);
     assert.equal(40,glass.percent[f].length);assert(0<=area&&area<=371.19);
     assert(glass.held[f]<=glass.heads[f+1]-glass.heads[f]);
     for(let j=0;j<40;j++){
       const x=glass.percent[f][j];
       assert(Number.isFinite(glass.z[f][j]));
       assert(glass.sleeping[f][j]>=0 && glass.sleeping[f][j]<=x);
       assert(0<=x&&x<=100);if(f)assert(x>=glass.percent[f-1][j]);
       if(glass.strikes[j][1]>f+90)assert.equal(x,0);
       if(f===239)assert.equal(x,100);
     }
   }
 }
 for(let k of ['hero','intact','splice','precision']){
   const {xyz,D,joins,ys,axis}=await load(k);
   const p=fs.readFileSync('out/trials/'+k+'.bin');
   let max=0;
   for(let f=0;f<240;f++){
      let i=f*(1125*52+120);
      assert(Math.abs(ys[f]-p.readDoubleLE(i))<.000051);
      for(let j=0;j<1125;j++){
          let ptr=i+24+j*52;
          if(j===259||j===264){
             const values=db.tracks[k].probe[j][f];
             assert(Math.abs(values[0]-p.readFloatLE(ptr+36))<.000006);
             assert(Math.abs(values[1]-p.readFloatLE(ptr+48)*180/Math.PI)<.00001);
             assert.equal(values[2],p.readFloatLE(ptr+40));
          }
          for(let d=0;d<6;d++){
              let decoded=xyz[(f*1125+j)*6+d]/800+[0,5,8][d%3];
              max=Math.max(max,Math.abs(decoded-p.readFloatLE(ptr+d*4)));
          }
          if(j<540)assert.equal(D[f*540+j]===255,!!p.readFloatLE(ptr+40));
          if(j<940)for(let d=0;d<3;d++){
             assert(Math.abs(axis[(940*f+j)*3+d]/127-p.readFloatLE(ptr+24+4*d))<.00394);
          }
      }
      for(let j=0;j<96;j++)assert.equal(joins[f*96+j],p.readUInt8(i+24+1125*52+j));
   }
   assert(max<.00063);console.log(k,xyz.length,'coordinates; peak error',max,'m');
 }
})().catch(err=>{console.error(err);process.exitCode=1});

// Exercise event handlers in a self-contained DOM/canvas stub. This does not
// generate images; ensure all projected coordinates and all controls remain
// usable across trajectories, including the new material and contact layers.
;(async()=>{
 const nodes=new Map();let commands=0;
 const geo=(_,...args)=>{assert(args.filter(q=>typeof q==='number').every(Number.isFinite)); commands++};
 const ctx=new Proxy({createImageData:(w,h)=>({data:new Uint8ClampedArray(4*w*h)})},{get:(target,name)=>target[name]??((...params)=>geo(name,...params))});
 function mock(id){
  let out={id,children:[],dataset:{},style:{},value:id==='rate'?'.5':'1',textContent:'',
   append(...s){this.children.push(...s)},replaceChildren(){this.children=[]},
   classList:{toggle(){}},scrollIntoView(){},setAttribute(){},click(){this.onclick?.()},getContext(){return ctx},
   getBoundingClientRect(){return {width:826,height:544}},
   querySelector(key){return make(id+key)}};
  return out;
 }
 function make(id){if(!nodes.has(id))nodes.set(id,mock(id));return nodes.get(id)}
 const document={getElementById:make,querySelectorAll:()=>[],createElement:k=>make(k+nodes.size)};
 make('data').textContent=JSON.stringify(db);
 const ui={document,window:{addEventListener(){}},Option:class{constructor(text,value){this.value=value}},Uint8Array,Int8Array,Int16Array,Blob,Response,DecompressionStream,atob,console};
 const execute=new vm.Script(js+`
 (async()=>{
  loaded.hero=await loadTrack('hero');loaded.intact=await loadTrack('intact');loaded.splice=await loadTrack('splice');loaded.precision=await loadTrack('precision');
  for(const id of ['front','side','sections','focus','probes'])$(id).click();
  for(const i of [90,97,105,125,139,151,230,246,274,314,329])go(i);
  if($('loads').hidden)throw Error('Missing contact readout');
  compare('nobearing');choose('intact');go(329);
  if(!$('loads').hidden || !$('probes').disabled)throw Error('Wrong contact layer');
  if(!$('budget').hidden)throw Error('Exposed unrelated glass');
  if($('cuts').textContent!==0)throw Error('Comparison cut count');
  choose('splice');
  if($('cuts').textContent!==23)throw Error('Splice cut count');
  filter('section');if($('events').children.length!==23)throw Error('Splice events');
  choose('precision');
  if($('events').children.length!==7)throw Error('Precision events');
  $('events').children[0].click();if(frame!==134)throw Error('Wrong precision clock');
  if($('windowmap').children.length!==40)throw Error('Glass map count');
  $('plate').click();if(frame!==106)throw Error('Wrong plate time');
  $('glass').click();
  for(let f of [90,98,101,133,204,266,329])go(f);
  if($('cuts').textContent!==7)throw Error('Precision cut count');
  $('windowmap').children[28].click();
  if(frame!==98)throw Error('Wrong direct impact time');
  $('followPane').click();
  if(db.glass.precision.percent[frame-90][21]<50)throw Error('Did not follow selected pane');
  $('v1').click();if(frame!==125)throw Error('Volume onset');
  $('v2').click();if(frame!==129)throw Error('Wrong first rest frame');
  $('v3').click();if(frame!==242)throw Error('Wrong nacelle frame');
  $('v4').click();
  if(frame!==329||!$('volRead').innerHTML.includes('3.16%')||$('budget').hidden)throw Error('Wrong final volume');
  if(!$('aperture').hidden)throw Error('Wrong selected window');
  masks=await loadMasks();$('spotlight').click();
  if(track!=='precision'||!glazing||frame!==140||$('aperture').hidden||lastMask!==50||selectedPane!==26||
      !$('gOld').textContent.includes('0.99%')||!$('gNew').textContent.includes('12.38%'))throw Error('Gate summary mismatch');
  $('g112').click();if($('gOld').textContent!==$('gNew').textContent)throw Error('Before break');
  $('gateNext').click();if(frame!==113)throw Error('Gate step');
  $('gatePrev').click();if(frame!==112)throw Error('Reverse step');
  $('g190').click();if(!$('gNew').textContent.includes('24.31%'))throw Error('Wrong falling projection');
  $('g227').click();if(frame!==227)throw Error('Gate half settlement');
  $('g267').click();if(!$('gateInfo').textContent.includes('82.69 L'))throw Error('Gate rest');
  $('gateSeek').oninput({target:{value:'125'}});if(frame!==125||lastMask!==35)throw Error('Gate sync');
  $('gateToLight').click();
  if(optIndex!==1||!$('optTime').textContent.includes('F124'))throw Error('Optics nearest frame');
  $('optButtons').children[3].click();
  if($('optFlat').textContent!=='18.4%'||$('optReal').textContent!=='46.5%'||
     $('optAfter').style.left!=='-200%'||$('optFull').style.top!=='-300%')throw Error('Optics coordinates');
  $('optWipe').oninput({target:{value:'23'}});
  if($('optLayer').style.clipPath!=='inset(0 77% 0 0)'||$('optBar').style.left!=='23%')throw Error('Wipe');
  $('optRef').click();if($('optBefore').style.left!=='0%')throw Error('Optical reference');
  $('optRef').click();if($('optBefore').style.left!=='-100%')throw Error('Facet reference');
  $('optGate').click();if(frame!==140||lastMask!==50)throw Error('Optics to projection');
  choose('hero');go(329);
  if(!$('aperture').hidden)throw Error('Precision results on hero');
  if($('cuts').textContent!==9)throw Error('Hero cut count');
  $('focus').click();$('roof').click();$('reset').click();filter('section');
  if($('events').children.length!==9)throw Error('Wrong section event list');
  $('events').children[0].click();
  if(frame!==125)throw Error('Failed event seek');
 })()`);
 await execute.runInNewContext(ui);assert(commands>50000);
 console.log('Verified interaction and canvas coordinates:',commands,'calls');
})().catch(err=>{console.error(err);process.exitCode=1});
