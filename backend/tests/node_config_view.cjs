const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../app/judgment_agent/web/console.js'), 'utf8');
const start = source.indexOf('function nodeLinks(');
const end = source.indexOf('const folded=', start);
assert.ok(start >= 0 && end > start);
const links = vm.runInNewContext(source.slice(start, end) + '\nnodeLinks');

test('function reads separate node receipts from unassigned historical requests', () => {
  const read = vm.runInNewContext(source.slice(source.indexOf('function functionReads('),
    source.indexOf('function resourceView(')) + '\nfunctionReads');
  const rule = {operation:'coverage', queries:['x']};
  const path = '/demo/event-library/query/x';
  const logs = [{path,node:'agent'}, {path}, {path:'/demo/event-library/query/y'}];
  assert.equal(read(logs,'step',rule).linked,false);
  assert.equal(read(logs,'step',rule).calls.length,1);
  logs.push({path,node:'step'});
  assert.equal(read(logs,'step',rule).linked,true);
  assert.equal(read(logs,'step',rule).calls[0].node,'step');
});

test('maps contracts across arbitrary renamed nodes, including optional inputs', () => {
  const a = {node_code:'alpha', contract:{output:'x'}};
  const b = {node_code:'beta', contract:{inputs:['x?','request'], output:'y'}};
  const c = {node_code:'gamma', contract:{inputs:['y']}};
  const d = links([a,b,c], b);
  assert.equal(d.inputs[0].sources[0], a);
  assert.equal(d.inputs[0].optional, true);
  assert.equal(d.inputs[1].sources.length, 0);
  assert.equal(d.consumers[0], c);
  assert.equal(links([a,b,c],a).consumers[0], b);
});

test('keeps alternate branches, excludes self and handles missing contracts', () => {
  const a = {contract:{output:'same'}};
  const b = {contract:{output:'same'}};
  const c = {contract:{output:'same',inputs:['same']}};
  assert.equal(links([a,b,c],c).inputs[0].sources.length, 2);
  assert.equal(links([a,b,c],c).consumers.length, 0);
  assert.equal(links([a,b,c],{}).consumers.length, 0);
});

test('Java contract uses selection and business identity without leaking the debug offer', () => {
  const contract = vm.runInNewContext(source.slice(start,end)+'\njavaContract');
  const pair=contract({flow_code:'changed',version:9,digest:'abc',local_debug:{
    tenant_id:'tenant',event_id:'e',business_version:'v',rule_digest:'private'}});
  assert.equal(pair.submit.flow_code,'changed');
  assert.equal(pair.submit.tenant_id,'tenant');
  assert.equal(pair.submit.version,9);
  assert.equal(pair.query.run_id,pair.accepted.run_id);
  assert.equal(JSON.stringify(pair).includes('private'),false);
});

test('scope, unselected choices, and actual results are distinct', () => {
  const status=vm.runInNewContext(source.slice(start,end)+'\nnodeState');
  const node={node_code:'other',parent_code:'new_route',slot:'choices',node_type:'Step'};
  const records={new_route:{output:'chosen'}};
  assert.equal(status(node,records,[],false),'范围外');
  assert.equal(status(node,records,null,false),'未命中');
  assert.equal(status(node,{},null,false),'无记录');
  assert.equal(status(node,{other:{status:'completed'}},null,false),'completed');
});

test('timeline groups tool and model actions by proof identifiers and keeps failures', () => {
  const group=vm.runInNewContext(source.slice(start,end)+'\nactionGroups');
  const rows=group([{kind:'model',序号:1},{kind:'model',序号:1},{kind:'tool',call_id:'x'},
    {kind:'tool',call_id:'y'},{kind:'http',call_id:'x'},{kind:'failure'}]);
  assert.deepEqual(Array.from(rows,x=>x.items.length),[2,2,1,1]);
  const retry=group([1,1,2,2,3,3].map(尝试=>({kind:'model',序号:1,尝试})));
  assert.deepEqual(Array.from(retry,x=>x.items.length),[2,2,2]);
});
