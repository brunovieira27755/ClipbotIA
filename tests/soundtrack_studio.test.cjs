const assert = require('node:assert/strict');
const { test } = require('node:test');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');

const src = readFileSync('static/studio.js', 'utf8');

function studioControls(){
  const elements = new Map();
  const el = id => {
    if(!elements.has(id))elements.set(id,
      {_value:'',get value(){return this._value;},set value(v){this._value=String(v);},checked:false,files:[],listeners:{},addEventListener(name,fn){this.listeners[name]=fn;},
       dispatchEvent(event){this.listeners[event.type]?.(event);},focus(){},replaceChildren(){}});
    return elements.get(id);
  };
  const studio = runInNewContext(src+'\nClipStudio',{document:{getElementById:el},
    window:{addEventListener(){}},URL,Event,setTimeout});
  studio.setup();
  studio.useSettings({});
  return {el,studio};
}
test('Studio hides/disables music controls without a file and keeps uploads backward compatible',()=>{
  const {el,studio}=studioControls();
  assert.equal(el('soundtrack-controls').hidden,true);
  assert.equal(el('soundtrack-controls').disabled,true);
  assert.equal(studio.readSettings().soundtrack,undefined);
  el('music').files=[{}];
  el('music').listeners.change();
  assert.equal(el('soundtrack-controls').hidden,false);
  assert.equal(el('soundtrack-controls').disabled,false);
  assert.deepEqual(JSON.parse(JSON.stringify(studio.readSettings().soundtrack)),
    {start_seconds:0,end_seconds:null,volume_percent:12,fade_in_seconds:0,fade_out_seconds:0});
  el('music').files=[];
  el('music').listeners.change();
  assert.equal(studio.readSettings().soundtrack,undefined);
});
test('Studio restores validated settings without treating empty fields as zero',()=>{
  const {el,studio}=studioControls();
  const soundtrack={start_seconds:12,end_seconds:32,volume_percent:17,fade_in_seconds:2,fade_out_seconds:3};
  el('music').files=[{}];
  studio.useSettings({soundtrack});
  assert.deepEqual(JSON.parse(JSON.stringify(studio.readSettings().soundtrack)),soundtrack);
  el('soundtrack-end').value='11';
  assert.throws(()=>studio.readSettings(), /depois do início/);
  el('soundtrack-end').value='';
  el('soundtrack-volume').value='';
  assert.throws(()=>studio.readSettings(), /segundos e o volume/);
});
