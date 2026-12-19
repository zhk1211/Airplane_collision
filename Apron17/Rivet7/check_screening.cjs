/* Exercise a generated film index without launching a browser or a player.
   Optional argument: local HTML. Does not initiate playback or IO outside project. */
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict"),crypto=require("node:crypto");
process.chdir(__dirname);
const html=fs.readFileSync(process.argv[2]||'Rivet7-Player.html','utf8');
const payload=html.split('id="db">')[1].split('</script>')[0],db=JSON.parse(payload);
const js=html.split('<script>')[1].split('</script>')[0];
assert([8,10].includes(db.clips.length));
assert.equal(db.pane.length,240);assert.equal(db.all.length,240);
assert.equal(db.pane[50][1].toFixed(2),'3.14');
assert.equal(db.all[239][1].toFixed(3),'0.106');
assert(db.pane.every(r=>Math.abs(r[0]-83.517696)<.001&&r[2]+r[3]<r[0]+.001));
assert(db.all.every(r=>Math.abs(r[0]-3.34070784)<4.e-6));
for(const item of db.clips){
 assert(/^movies\/Rivet7-[A-Za-z0-9-]+\.mp4$/.test(item.path));
 assert.equal(crypto.createHash('sha256').update(fs.readFileSync(item.path)).digest('hex'),item.sha256)
}
const nodes=new Map();
function mock(){return {textContent:'',children:[],value:'1',currentTime:0,paused:true,
  setAttribute(k,v){this[k]=v},append(b){this.children.push(b)},replaceChildren(){this.children=[]},
  pause(){this.paused=true;this.onpause?.()},play(){this.paused=false;this.onplay?.();return Promise.resolve()},
  load(){this.onloadedmetadata()},click(){this.onclick?.()}}}
const el=id=>{if(!nodes.has(id))nodes.set(id,mock());return nodes.get(id)};
el('db').textContent=payload;
const doc={getElementById:el,createElement:mock};
const box={document:doc,window:{addEventListener(){}},location:{hash:'#wide76'},requestAnimationFrame(){}};
new vm.Script(js+`
 function test(b,m){if(!b)throw Error(m)}
 const chooseKey=k=>buttons[db.clips.findIndex(a=>a.key===k)].click();
 test(v.src.includes('wide76'),'Wrong initial film');
 $('seek').oninput({target:{value:50}});test(displayed===50,'seek error');
 chooseKey('rain76');test(displayed===50&&$('stats').innerHTML.includes('3.14 L'),'same timeline');
 $('toggle').click();test(!v.paused,'play');
 chooseKey('pane26');test(!v.paused&&index()===50,'moving change');
 $('next').click();test(v.paused&&index()===51,'step');
 $('back').click();test(v.paused&&index()===50,'reverse');
 chooseKey('C05-solid');test(index()===0&&$('clock').textContent.includes('C090')&&!$('stats').innerHTML,'mixed timebase');
 $('events').children[3].click();test(index()===135,'wrong fracture frame');
 chooseKey('slow76');test(index()===135,'slow switch');
 chooseKey('connections-ABC');test(index()===0&&!$('stats').innerHTML,'glass on bare frame');
 for(let n=0;n<buttons.length;n++){
   buttons[n].click();
   for(let p of [0,35,50,100,200,239]){seek(p);test(index()===p&&displayed===p,'seek '+p)}
   $('next').click();test(index()===239,'overrun');
   test($('direct').href===v.src,'direct film URL');
 }
`).runInNewContext(box);
console.log('Verified player controls, two clocks and '+db.clips.length+' media hashes');
