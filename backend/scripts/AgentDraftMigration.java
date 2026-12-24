import java.io.*;
import java.nio.charset.StandardCharsets;
import java.sql.*;
import java.util.*;

/** Development migration only. Reads target, credentials and reviewed draft manifest from stdin. */
public class AgentDraftMigration {
    static void check(boolean ok) { if (!ok) throw new IllegalStateException("Draft baseline or readback mismatch"); }
    static PreparedStatement bind(Connection db, String sql, Object... args) throws SQLException {
        var p = db.prepareStatement(sql);
        for (int i=0; i<args.length; i++) p.setObject(i+1,args[i]);
        return p;
    }
    static String single(Connection db, String sql, Object... args) throws SQLException {
        try(var p=bind(db,sql,args);var r=p.executeQuery()) {
            check(r.next()); String s=r.getString(1); check(!r.next()); return s;
        }
    }
    static void change(Connection db, int count, String sql, Object... args) throws SQLException {
        try(var p=bind(db,sql,args)) { check(p.executeUpdate()==count); }
    }
    static void migrate(Connection db, String input) throws SQLException {
        db.setAutoCommit(false);
        db.setTransactionIsolation(Connection.TRANSACTION_SERIALIZABLE);
        try(var s=db.createStatement()) {
            s.execute("SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='8s'; SET LOCAL search_path=pg_catalog,public");
            s.execute("LOCK TABLE public.agent,public.agent_version,public.orchestration,public.orchestration_node IN SHARE ROW EXCLUSIVE MODE NOWAIT");
            check("judgment:deerflow".equals(single(db,"select current_database()||':'||current_user")));
            check("0".equals(single(db,"select count(*) from public.agno_jobs where status not in ('completed','failed','cancelled')")));
            check("8".equals(single(db,"select count(*) from public.agent where tenant_id='demo' and agent_type='ANALYST'")));
            try(var p=bind(db,"select id,name,resources from jsonb_to_recordset(?::jsonb->'agents') as x(id text,name text,resources jsonb)",input);var r=p.executeQuery()) {
                int n=0;
                while(r.next()) {
                    n++; var id=r.getString(1); var name=r.getString(2); var resources=r.getString(3);
                    check("0".equals(single(db,"select count(*) from jsonb_array_elements(?::jsonb) a where not exists (select 1 from public.capability_version v join public.capability c on c.tenant_id=v.tenant_id and c.id=v.capability_id where v.tenant_id='demo' and c.kind='PROMPT' and v.capability_id=a->>'id' and v.version=(a->>'version')::int and v.status='DRAFT')",resources)));
                    if ("0".equals(single(db,"select count(*) from public.agent where tenant_id='demo' and id=?",id))) {
                        change(db,1,"insert into public.agent(tenant_id,id,name,agent_type,enabled) values('demo',?,?,'GENERAL',false)",id,name);
                        change(db,1,"insert into public.agent_version(tenant_id,agent_id,version,resources,status) values('demo',?,1,?::jsonb,'DRAFT')",id,resources);
                    }
                    check("1".equals(single(db,"select count(*) from public.agent a join public.agent_version v on a.tenant_id=v.tenant_id and a.id=v.agent_id where a.tenant_id='demo' and a.id=? and a.name=? and a.agent_type='GENERAL' and not a.enabled and a.category_id is null and v.version=1 and v.status='DRAFT' and v.resources=?::jsonb",id,name,resources)));
                }
                check(n==4);
            }
            check("12".equals(single(db,"select count(*) from public.agent where tenant_id='demo'")));
            try(var p=bind(db,"select code,base,original,nodes from jsonb_to_recordset(?::jsonb->'flows') as x(code text,base int,original jsonb,nodes jsonb)",input);var r=p.executeQuery()) {
                while(r.next()) {
                    var code=r.getString(1); int base=r.getInt(2); var original=r.getString(3); var nodes=r.getString(4);
                    int size=Integer.parseInt(single(db,"select jsonb_array_length(?::jsonb)",nodes));
                    check(size>0 && "DRAFT".equals(single(db,"select status from public.orchestration where tenant_id='demo' and flow_code=? and version=?",code,base)));
                    String match="select jsonb_agg(to_jsonb(n)-'tenant_id'-'flow_code'-'version' order by node_code)=?::jsonb from public.orchestration_node n where tenant_id='demo' and flow_code=? and version=?";
                    check("t".equals(single(db,match,original,code,base)));
                    int latest=Integer.parseInt(single(db,"select max(version) from public.orchestration where tenant_id='demo' and flow_code=?",code));
                    if(latest==base) {
                        change(db,1,"insert into public.orchestration(tenant_id,flow_code,version,flow_name,options,remark) select tenant_id,flow_code,version+1,flow_name,options,'迁移草稿，规则目录、人工审核与资源待核验，禁止发布' from public.orchestration where tenant_id='demo' and flow_code=? and version=?",code,base);
                        change(db,size,"insert into public.orchestration_node(tenant_id,flow_code,version,node_code,node_name,node_type,parent_code,slot,position,config,contract,remark) select 'demo',?,?,node_code,node_name,node_type,parent_code,slot,position,config,contract,remark from jsonb_populate_recordset(null::public.orchestration_node,?::jsonb)",code,base+1,nodes);
                    } else check(latest==base+1);
                    check("DRAFT".equals(single(db,"select status from public.orchestration where tenant_id='demo' and flow_code=? and version=?",code,base+1)));
                    check("t".equals(single(db,match,nodes,code,base+1)));
                    System.out.println(code+" draft checked: "+(base+1)+" nodes="+size);
                }
            }
        }
    }
    public static void main(String[] args) throws Exception {
        var in = new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        String url=in.readLine(), user=in.readLine(), pass=in.readLine(), input=in.readLine();
        check(url.matches("jdbc:postgresql://[0-9.]+:5432/judgment") && user.equals("deerflow"));
        Properties props=new Properties(); props.setProperty("user",user);props.setProperty("password",pass);props.setProperty("connectTimeout","5");props.setProperty("socketTimeout","12");
        try(Connection db=DriverManager.getConnection(url,props)) {
            try {
                migrate(db,input);
                if(Arrays.equals(args,new String[]{"--commit-drafts"})) {db.commit();System.out.println("Committed");}
                else {db.rollback();System.out.println("Rehearsal rolled back");}
            } catch(Exception e) {db.rollback();throw e;}
        } catch(SQLException e) {System.err.println("Database error SQLSTATE="+e.getSQLState()+"; "+e.getClass().getSimpleName());System.exit(1);}
    }
}
