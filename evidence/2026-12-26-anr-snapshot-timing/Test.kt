import org.androidcontrol.app.regression.RecorderAnrThreads as T
fun main(){
 val p=T.PACKAGE
 val date="2026-12-26 22:15:01.123456789+0000"
 fun chunk(pid:Int=42,pkg:String=p,whenText:String=date,main:String="first",end:Boolean=true,extra:String="") =
   "----- pid $pid at $whenText -----\nCmd line: $pkg\n\"main\" prio=5 tid=1 Runnable\n  at $main\n\"Other\" prio=5 tid=7 Runnable\n  at secrets.Other\n$extra"+if(end)"----- end $pid -----\n" else ""
 fun test(name:String,fn:()->Unit){fn();println("PASS $name")}
 test("no unrelated pid or package"){check(T.selectSnapshots(chunk(41)+chunk(pkg="other"),42).snapshots.isEmpty())}
 test("capture timestamp preserved not free header"){val s=T.selectSnapshots(chunk(),42).snapshots.single();check(s.capturedAt==date&&s.complete&&s.threads.any{it.contains("first")}&&s.threads.none{it.contains("Other")})}
 test("multiple matching snapshots remain separate"){val s=T.selectSnapshots(chunk(main="one")+chunk(whenText="2026-12-26 22:15:04+0000",main="two"),42);check(s.snapshots.size==2&&s.snapshots[0].threads.none{it.contains("two")}&&s.snapshots[1].threads.none{it.contains("one")});check(T.select(chunk(main="one")+chunk(main="two"),42).count{it.startsWith("\"main\"")}==2)}
 test("unparseable timestamp omitted"){check(T.selectSnapshots(chunk(whenText="arbitrary-secret header"),42).snapshots.single().capturedAt==null)}
 test("incomplete dump explicitly marked"){check(!T.selectSnapshots(chunk(end=false),42).snapshots.single().complete)}
 test("mismatched end explicitly incomplete"){val x=chunk().replace("end 42","end 43");check(!T.selectSnapshots(x,42).snapshots.single().complete)}
 test("target pid reused by different package isolated"){val s=T.selectSnapshots(chunk()+chunk(pkg="other",main="secret.shh"),42);check(s.snapshots.size==1&&s.snapshots[0].threads.none{it.contains("secret")})}
 test("conflicting command lines reject block"){check(T.selectSnapshots(chunk(extra="Cmd line: other\n"),42).snapshots.isEmpty())}
 test("exact instrumentation thread retained"){val instr="\"Instr: org.androidcontrol.app.regression.RecorderMediaInstrumentation\" prio=5 tid=9 Runnable\n  at diag.run\n";check(T.selectSnapshots(chunk(extra=instr),42).snapshots.single().threads.any{it.contains("diag.run")})}
 test("caps target snapshots and exposes overflow"){val s=T.selectSnapshots((1..6).joinToString(""){chunk(main="snap$it")},42);check(s.snapshots.size==4&&s.overflow&&s.snapshots.none{a->a.threads.any{it.contains("snap6")}})}
 test("never exports arbitrary header or non-target stack"){val s=T.selectSnapshots(chunk(whenText="private XYZ",extra="\"thread XYZ\" prio=5\n  at private.XYZ\n"),42).snapshots.single();check(!s.toString().contains("XYZ"))}
 test("size fence"){check(runCatching{T.selectSnapshots("x".repeat(T.MAX_BYTES+1),42)}.isFailure)}
 test("empty snapshots can retain capture timestamp"){val x=chunk().replace("\"main\"","\"worker\"");val s=T.selectSnapshots(x,42).snapshots.single();check(s.capturedAt==date&&s.threads.isEmpty())}
}
