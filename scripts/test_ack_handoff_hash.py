#!/usr/bin/env python3
"""Exercise the actual handoff hash subprocess and its fail-closed checks."""
import hashlib, subprocess, tempfile, time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
s=(root/'device/huawei/lya/ack/android-init/android-handoff.h').read_text()
a=s.index('static bool handoff_hash(');b=s.index('\nstatic bool handoff_read_equals(',a)
code=s[a:b].replace('execl("/system/bin/toybox", "toybox", "sha256sum", path,','execl("/usr/bin/sha256sum", "sha256sum", path,')
host=r'''
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static void log_message(const char*,...) {}
static void delay() { timespec t={0,100000000};nanosleep(&t,nullptr); }
'''+code+r'''
int main(int argc,char** argv) {
 if(argc!=3)return 10;
 for(int i=0;i<10;i++) if(!handoff_hash(argv[1],argv[2]))return 11;
 if(handoff_hash(argv[1],"0000000000000000000000000000000000000000000000000000000000000000"))return 12;
 if(handoff_hash("/definitely-missing-lya-handoff",argv[2]))return 13;
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-handoff-hash-') as d:
 d=Path(d);source=d/'test.cpp';exe=d/'test';data=d/'payload';source.write_text(host);data.write_bytes(b'LYA handoff hash test\n')
 subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-Werror',str(source),'-o',str(exe)],check=True)
 t=time.monotonic();subprocess.run([str(exe),str(data),hashlib.sha256(data.read_bytes()).hexdigest()],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);elapsed=time.monotonic()-t
 # Exercise a child that closes stdout and hangs, using a one-second deadline
 # only in this host test to avoid waiting for the production 90-second limit.
 sleeper=d/'hang';sleeper.write_text('#!/bin/sh\nexec 1>&-\nexec sleep 30\n');sleeper.chmod(0o755)
 hung=host.replace('/usr/bin/sha256sum',str(sleeper)).replace('now.tv_sec - start.tv_sec >= 90','now.tv_sec - start.tv_sec >= 1')
 main_start=hung.index('int main(int argc,char** argv) {')
 hung=hung[:main_start]+r'''int main(int argc,char** argv) { return argc==3 && !handoff_hash(argv[1],argv[2]) ? 0 : 1; }'''
 source.write_text(hung);subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-Werror',str(source),'-o',str(exe)],check=True)
 subprocess.run([str(exe),str(data),'0'*64],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4)
print(f'HANDOFF_HASH_SUCCESS_AND_FAILURE_CASES_PASS elapsed={elapsed:.3f}s')
