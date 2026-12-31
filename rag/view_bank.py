import main as m,json
with m.transaction() as c:
 c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
 tables=c.execute('''select t.table_schema as "Schema",t.table_name as "Table",string_agg(k.column_name,', ' order by k.ordinal_position) as "Columns" from (select schemaname table_schema,tablename table_name from pg_tables) t join (select n.nspname table_schema,c.relname table_name,a.attname column_name,a.attnum ordinal_position from pg_attribute a join pg_class c on a.attrelid=c.oid join pg_namespace n on n.oid=c.relnamespace where a.attnum>0 and not a.attisdropped) k using(table_schema,table_name) where true and t.table_schema in ('public','rag') group by 1,2 order by 1,2''').fetchall()
 rows=c.execute('''select c.name as "Name",c.email as "Email",coalesce(p.state,'New') as "Status",c.source as "Source",c.id as "Candidate ID",c.org as "Organization",c.actor as "Actor",c.created as "Created (Unix)" from candidates c left join profiles p on p.org=c.org and p.candidate=c.id order by lower(c.name),c.id''').fetchall()
 c.execute('set local role techvault_rag_worker')
 docs=c.execute('''select candidate_id,designation,current_company,location,total_experience_years,skills from rag.documents where is_active''').fetchall()
 extra={d['candidate_id']:d for d in docs}
 for r in rows:
  d=extra.get(r['Candidate ID'],{})
  r.update(Designation=d.get('designation'),Company=d.get('current_company'),Location=d.get('location'),Years=d.get('total_experience_years'),Skills=', '.join(d.get('skills',[])))
 print(json.dumps(dict(rows=rows,tables=tables),default=str))

