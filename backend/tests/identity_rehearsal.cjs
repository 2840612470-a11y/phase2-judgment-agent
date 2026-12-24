const {PGlite} = require(process.env.JUDGMENT_PGLITE_MODULE);
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const script = n => fs.readFileSync(path.join(__dirname, '../scripts', n), 'utf8');
(async () => {
  const db = new PGlite();
  try {
    const migration = script('migrate_agent_identity.sql');
    const schema = script('public_config.sql');
    const ddl = schema.slice(schema.indexOf('CREATE TABLE public.agent ('),schema.indexOf('CREATE TABLE public.agent_version'));
    const insert = (id,type,category,role,tenant='t') => db.query('INSERT INTO public.agent(tenant_id,id,name,agent_type,category_id,analyst_type) VALUES($1,$2,$2,$3,$4,$5)',[tenant,id,type,category,role]);
    await db.exec(`CREATE TABLE public.agent(tenant_id text,id text,name text not null,category_id text not null,analyst_type text not null check(analyst_type in ('市场','政策','数据','技术')),enabled boolean default false not null,remark text,primary key(tenant_id,id),unique(tenant_id,category_id,analyst_type));
      INSERT INTO public.agent VALUES('t','old','original','c','市场',true);
      CREATE TABLE public.ref(tenant_id text,id text,foreign key(tenant_id,id) references public.agent);
      INSERT INTO public.ref VALUES ('t','old');`);
    await assert.rejects(db.exec(migration), /target|guard/);
    const run = async () => {
      await db.exec("BEGIN ISOLATION LEVEL REPEATABLE READ; SET LOCAL judgment.stage='agent-identity-rehearsal';");
      await db.exec(migration);
    };
    await run(); await db.exec('ROLLBACK');
    assert.equal((await db.query('select * from public.agent')).rows[0].agent_type,undefined);
    await run(); await db.exec('COMMIT');
    await insert('existing','GENERAL',null,null);
    await run(); await db.exec('COMMIT');
    assert.equal((await db.query('select agent_type from public.agent join public.ref using(tenant_id,id) where enabled')).rows[0].agent_type,'ANALYST');
    assert.equal((await db.query("select agent_type from public.agent where id='existing'")).rows[0].agent_type,'GENERAL');
    for (const fresh of [false,true]) {
      if (fresh) {
        await db.exec('DROP TABLE public.ref; DROP TABLE public.agent;'+ddl);
        await insert('old','ANALYST','c','市场');
      }
      await insert('one','GENERAL',null,null); await insert('two','GENERAL','c',null);
      await insert('old','ANALYST','c','市场','other');
      for (const args of [['GENERAL',null,'政策'],['ANALYST','c',null],['ANALYST',null,'数据'],['OTHER',null,null],['GENERAL',' ',null],['ANALYST','c','市场'],[null,null,null]]) {
        await assert.rejects(insert('bad',...args), e=>['23514','23505','23502'].includes(e.code));
      }
    }
  } finally {await db.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
