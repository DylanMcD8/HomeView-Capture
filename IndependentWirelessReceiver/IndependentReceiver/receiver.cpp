#include "raop.h"
#include "dnssd.h"
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <csignal>
#include <unistd.h>
#include <sys/stat.h>
#include <ctime>
#include <mutex>
#include <fcntl.h>
#include <cerrno>
static volatile sig_atomic_t stopped=0;
static std::mutex lock;
static FILE*videoFile=nullptr;
static const char *statePath=nullptr;
static size_t frameCount=0;
static bool writeFailed=false;
static bool fileHEVC=false;
static int videoFD=-1;
static void quit(int){stopped=1;}
static void noop(void*){}
static void logline(void*,int level,const char*msg){if(level<=6)fprintf(stderr,"%s\n",msg);}
static void audio(void*,raop_ntp_t*,audio_decode_struct*){}
static void video(void*,raop_ntp_t*,video_decode_struct*d){
    std::lock_guard<std::mutex>g(lock);
    if(writeFailed || !d || d->data_len <= 0)return;
    if(videoFile && fileHEVC != d->is_h265){
        fprintf(stderr,"CAPTURE_ERROR codec changed; refusing mixed bitstream\n");
        writeFailed=true;stopped=1;return;
    }
    if(!videoFile){
        char p[2048];
        int n=snprintf(p,sizeof(p),"%s/received.%s",statePath,d->is_h265?"h265":"h264");
        if(n<0 || n>=static_cast<int>(sizeof(p))){writeFailed=true;stopped=1;return;}
        int fd=videoFD>=0 ? dup(videoFD) : open(p,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
        if(fd<0){perror("CAPTURE_ERROR creating bitstream");writeFailed=true;stopped=1;return;}
        videoFile=fdopen(fd,"wb");
        if(!videoFile){close(fd);writeFailed=true;stopped=1;return;}
        fileHEVC=d->is_h265;
    }
    if(fwrite(d->data,1,d->data_len,videoFile)!=static_cast<size_t>(d->data_len) || fflush(videoFile)){
        perror("CAPTURE_ERROR writing bitstream");writeFailed=true;stopped=1;return;
    }
    frameCount++;
}
static int dimensions(void*,video_codec_t c,unsigned short sw,unsigned short sh,unsigned short x,unsigned short y,unsigned short w,unsigned short h){printf("STREAM_HEADER_METADATA unverified_source=%ux%u crop=%u,%u %ux%u codec=%s\n",sw,sh,x,y,w,h,c==VIDEO_CODEC_H265?"HEVC":"H264");return 0;}
static double volume(void*){return -144.0;}
static void setVolume(void*,float){}
static void reset(void*,int){}
static void videoReset(void*,reset_type_t){}
static void format(void*,unsigned char*,unsigned short*,bool*,bool*,uint64_t*){}
static void data(void*,const void*,int){}
static void progress(void*,uint32_t*,uint32_t*,uint32_t*){}
static void remote(void*,const char*,const char*){}
// Keep in sync with control.py and NativeWirelessCapture.swift.
static bool supportedModel(const char*model){return model && (!strcmp(model,"HomeAccessory17,1") || !strcmp(model,"HomeAccessory17,2"));}
static void client(void*,char*,char*model,char*,bool*admit){*admit=supportedModel(model);printf("CLIENT model=%s admitted=%s\n",model?model:"unknown",*admit?"yes":"no");}
static void pin(void*,char*p){printf("RECEIVER_PAIRING_PIN %s\n",p);}
static void reg(void*,const char*,const char*,const char*){puts("Receiver client pairing completed");}
static bool registered(void*,const char*){return false;}
static const char*password(void*,int*l){*l=0;return "";}
int main(int argc,char**argv){
if(argc!=3 && argc!=5){fprintf(stderr,"Usage: %s STATE_DIRECTORY SECONDS [--video-fd FD]\n",argv[0]);return 2;}
statePath=argv[1];int seconds=atoi(argv[2]);
if(argc==5){if(strcmp(argv[3],"--video-fd"))return 2;videoFD=atoi(argv[4]);if(videoFD<3 || fcntl(videoFD,F_GETFD)<0)return 2;}
if(seconds<0 || seconds>300 || (seconds==0 && videoFD<0))return 2;
umask(0077);signal(SIGPIPE,SIG_IGN);
if(mkdir(statePath,0700)<0 && errno!=EEXIST){perror("state directory");return 2;}
struct stat stateStat={};
if(lstat(statePath,&stateStat)<0 || !S_ISDIR(stateStat.st_mode) || stateStat.st_uid!=getuid() || (stateStat.st_mode&0077)){
    fprintf(stderr,"State directory must be owned by you with mode 0700, not a symlink\n");return 2;
}
setbuf(stdout,nullptr);signal(SIGINT,quit);signal(SIGTERM,quit);
raop_callbacks_t cb={};cb.audio_process=audio;cb.video_process=video;cb.video_set_codec_and_size=dimensions;cb.conn_init=noop;cb.conn_destroy=noop;cb.conn_feedback=noop;cb.conn_reset=reset;cb.video_reset=videoReset;cb.video_pause=noop;cb.video_resume=noop;cb.audio_flush=noop;cb.video_flush=noop;cb.audio_set_client_volume=volume;cb.audio_set_volume=setVolume;cb.audio_get_format=format;cb.audio_set_metadata=data;cb.audio_set_coverart=data;cb.audio_stop_coverart_rendering=noop;cb.audio_set_progress=progress;cb.audio_remote_control_id=remote;cb.export_dacp=remote;cb.report_client_request=client;cb.display_pin=pin;cb.register_client=reg;cb.check_register=registered;cb.passwd=password;
const char hw[6]={0x02,0x48,0x56,0x10,static_cast<char>(0x88),0x01};int err=0;constexpr char receiverName[]="HomeView Capture";auto dns=dnssd_init(receiverName,sizeof(receiverName)-1,hw,6,1,&err);if(!dns||err){fprintf(stderr,"DNS init error %d\n",err);return 3;}
auto r=raop_init(&cb);if(!r)return 4;raop_set_log_callback(r,logline,nullptr);raop_set_log_level(r,6);char key[2048];snprintf(key,sizeof(key),"%s/receiver.key",statePath);if(raop_init2(r,0,"02:48:56:10:88:01",key))return 5;raop_set_dnssd(r,dns);raop_set_plist(r,"width",1088);raop_set_plist(r,"height",1088);raop_set_plist(r,"maxFPS",30);raop_set_plist(r,"pin",1000+arc4random_uniform(9000));unsigned short tcp[2]={0,0},udp[3]={0,0,0};raop_set_tcp_ports(r,tcp);raop_set_udp_ports(r,udp);unsigned short port=0;if(raop_start_httpd(r,&port)<0)return 6;raop_set_port(r,port);
printf("LISTENING port=%u requested=1088x1088 seconds=%d PIN-required=yes Bonjour-advertising=no\n",port,seconds);
for(int i=0;!stopped && (seconds==0 || i<seconds);i++)sleep(1);raop_destroy(r);dnssd_destroy(dns);if(videoFile && fclose(videoFile))writeFailed=true;printf("FINISHED videoPackets=%zu\n",frameCount);return writeFailed?7:0;}
