// SPDX-License-Identifier: Apache-2.0
// Fixed, bounded PID1 probe: adbd retains its AF_UNIX-only socket filter.
#include <linux/netlink.h>
#include <poll.h>

static void maybe_android_uevent_probe() {
    if (!handoff_request("/tmp/lya-android17-uevent-probe", "ANDROID17_UEVENT_PROBE\n")) return;
    if (getpid()!=1 || getuid() || getgid() || prctl(PR_GET_SECCOMP)!=0 ||
        !handoff_read_equals("/proc/sys/kernel/tainted","0")) {
        log_message("UEVENT_PROBE rejected PID1/uid/filter/taint");
        return;
    }
    int fd=socket(AF_NETLINK,SOCK_DGRAM|SOCK_CLOEXEC|SOCK_NONBLOCK,NETLINK_KOBJECT_UEVENT);
    if(fd<0) { log_message("UEVENT_PROBE socket error=%d",errno); return; }
    int size=16*1024*1024, on=1;
    int a=setsockopt(fd,SOL_SOCKET,SO_RCVBUF,&size,sizeof(size));
    socklen_t len=sizeof(size); int b=getsockopt(fd,SOL_SOCKET,SO_RCVBUF,&size,&len);
    int c=setsockopt(fd,SOL_SOCKET,SO_PASSCRED,&on,sizeof(on));
    struct sockaddr_nl addr={};addr.nl_family=AF_NETLINK;addr.nl_groups=0xffffffff;
    int bound=bind(fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr));
    log_message("UEVENT_PROBE socket fd=%d rcv=%d get=%d bytes=%d cred=%d bind=%d errno=%d",fd,a,b,size,c,bound,errno);
    if(a || b || c || bound) { close(fd); return; }
    const char* nodes[]={"/sys/class/block/sdd60/uevent","/sys/class/block/sdd61/uevent"};
    for(const char* path:nodes) {
        char data[1024]={}, resolved[1024]={};
        int result=read_text(path,data,sizeof(data));
        for(char* p=data;*p;++p) if(*p=='\n') *p='|';
        log_message("UEVENT_PROBE sysfs %s read=%d value=%s",path,result,data);
        log_message("UEVENT_PROBE realpath %s = %s",path,realpath(path,resolved)?resolved:"FAILED");
        int r=write_text(path,"add\n");
        log_message("UEVENT_PROBE replay %s result=%d errno=%d",path,r,errno);
    }
    unsigned events=0, accepted=0, targets=0;
    // At most two seconds of waits, plus at most 64 bounded receives.
    for(unsigned tick=0;tick<20 && events<64;++tick) {
        struct pollfd pfd={fd,POLLIN,0};
        int result=poll(&pfd,1,100);
        if(result<0) { log_message("UEVENT_PROBE poll error=%d",errno); break; }
        if(!result) continue;
        for(unsigned i=0;i<64 && events<64;++i) {
            char data[4096]={};
            alignas(struct cmsghdr) char control[CMSG_SPACE(sizeof(struct ucred))]={};
            struct sockaddr_nl sender={}; struct iovec iov={data,sizeof(data)-2};
            struct msghdr msg={};msg.msg_name=&sender;msg.msg_namelen=sizeof(sender);
            msg.msg_iov=&iov;msg.msg_iovlen=1;msg.msg_control=control;msg.msg_controllen=sizeof(control);
            ssize_t count=recvmsg(fd,&msg,MSG_DONTWAIT);
            if(count<0) { if(errno!=EAGAIN) log_message("UEVENT_PROBE recv error=%d",errno); break; }
            ++events;
            const struct cmsghdr* cm=CMSG_FIRSTHDR(&msg);
            bool cred=cm && cm->cmsg_level==SOL_SOCKET && cm->cmsg_type==SCM_CREDENTIALS && cm->cmsg_len>=CMSG_LEN(sizeof(struct ucred));
            struct ucred u={};if(cred) memcpy(&u,CMSG_DATA(cm),sizeof(u));
            bool valid=cred && !sender.nl_pid && sender.nl_groups && !(msg.msg_flags&(MSG_TRUNC|MSG_CTRUNC));
            if(valid) ++accepted;
            for(ssize_t j=0;j<count;++j) if(!data[j]) data[j]='|';
            bool target=strstr(data,"DEVNAME=sdd60|") || strstr(data,"DEVNAME=sdd61|");
            if(target) ++targets;
            log_message("UEVENT_PROBE recv n=%zd pid=%u groups=%x cred=%d uid=%u cpid=%d flags=%x accepted=%d target=%d",count,sender.nl_pid,sender.nl_groups,cred,u.uid,u.pid,msg.msg_flags,valid,target);
            if(target) log_message("UEVENT_PROBE target %s",data);
        }
    }
    close(fd);
    log_message("UEVENT_PROBE COMPLETE events=%u accepted=%u targets=%u",events,accepted,targets);
}
