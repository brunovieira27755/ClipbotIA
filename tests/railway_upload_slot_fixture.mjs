import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";
const {PGlite}=await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE).href);
const db=new PGlite();
try {
  await db.exec(`create table public.projects (
      id uuid primary key, user_id uuid not null, status text not null,
      source_path text, source_size_bytes bigint, lower_media_ext text,
      lower_size_bytes bigint, music_bytes bigint, source_fingerprint text
  );
  create unique index rabbit_tus_one_open_large_draft on public.projects(user_id)
    where source_fingerprint is not null and status in ('draft','uploaded','processing');`);
  const migration=readFileSync(new URL("../sql/rabbit_railway_large_upload_pilot.sql",import.meta.url),"utf8");
  await db.exec(migration);
  await db.exec(migration);
  const owner="11111111-1111-4111-8111-111111111111";
  const other="22222222-2222-4222-8222-222222222222";
  const id=n=>"33333333-3333-4333-8333-"+String(n).padStart(12,"0");
  const insert=(n,status="draft",who=owner)=>db.query(
    `insert into projects(id,user_id,status,source_path,source_size_bytes,source_fingerprint)
       values($1,$2,$3,$4,2000000000,$5)`,[id(n),who,status,`${who}/${id(n)}/source-s3-v1.mp4`,"a".repeat(64)]);
  const state=(n,status)=>db.query("update projects set status=$1 where id=$2",[status,id(n)]);
  await insert(1);
  await assert.rejects(insert(2),{code:"23505"});
  await insert(3,"draft",other);
  await state(1,"uploaded");
  await assert.rejects(insert(2),{code:"23505"});
  await state(1,"queued");
  await insert(2);
  await state(1,"processing");
  await state(2,"cancelled");
  await insert(4);
  await assert.rejects(insert(5),{code:"23505"});
  assert.deepEqual((await db.query("select status from projects where user_id=$1 order by id",[owner])).rows,
    [{status:"processing"},{status:"cancelled"},{status:"draft"}]);
  console.log("2 GB: one open upload per owner; cancelling frees the slot; existing queued job can start.");
} finally {
  await db.close();
}
