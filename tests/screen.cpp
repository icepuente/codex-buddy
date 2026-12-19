#include <cassert>
#include <cstdio>
#include "../firmware/src/screen.h"

int main(int argc, char** argv) {
    buddy::Sample s;
    buddy::Screen display;
    const uint32_t now=0xffffff00U;
    uint8_t input[20]={'C','B',1,5,255,42,0,1,0,0,0,0,0,0,0,0,0x10,0x0e,0,0};
    assert(!s.load(input,19,now));
    assert(s.load(input,20,now));
    assert(s.online(now+34000) && !s.online(now+35000));
    assert(s.left[1]==3600 && s.pct[1]==42 && s.state==art::ID_PATCH);
    input[5]=101;
    assert(!s.load(input,20,now) && s.pct[1]==42);
    input[5]=100;
    input[6]=8;
    assert(!s.load(input,20,now));
    input[6]=7;
    assert(s.load(input,20,now) && (s.flags & buddy::LARGE_METERS));
    input[6]=0;
    input[3]=art::COUNT;
    assert(!s.load(input,20,now));
    for (int i=0;i<art::COUNT;i++) {
        input[3]=i;
        for (int j=0;j<art::FRAMES;j++) {
            input[7]=j;
            assert(s.load(input,20,now));
            display.render(s,now,false,80,true);
            for (auto& row:display.px) for (auto c:row) assert(c<16);
        }
    }
    display.render(s,now,true,80,false);
    assert(display.px[76][15]==buddy::RED);
    display.render(s,now+60000,true,-1,false);
    assert(display.px[76][15]!=buddy::RED);
    for (int i=0;i<2;++i) {
        uint32_t length=buddy::duration[i];
        assert(buddy::pace(i,25,length/2)==50);
        assert(buddy::pace(i,50,length/2)==100);
        assert(buddy::pace(i,75,length/2)==150);
        assert(buddy::pace(i,0,length/2)==0);
        assert(buddy::pace(i,50,0)==-1 && buddy::pace(i,50,length)==-1);
        assert(buddy::pace(i,50,length+1)==-1);
    }
    s.pct[0]=75; s.left[0]=9000; s.pct[1]=255;
    s.flags=buddy::LARGE_METERS;
    display.render(s,now,false,80,false);
    assert(display.px[115][15]==buddy::MINT && display.px[124][110]==buddy::MINT);
    assert(display.px[130][99]==buddy::GOLD);
    display.render(s,now,true,80,false);
    assert(display.px[88][99]==buddy::GOLD);
    s.pct[1]=25; s.left[1]=302400;
    display.render(s,now,true,80,false);
    assert(display.px[61][99]==buddy::GOLD && display.px[116][85]==buddy::MINT);
    display.render(s,now,false,80,false);
    assert(display.px[108][92]==buddy::GOLD && display.px[148][65]==buddy::MINT);
    for (int j=0;j<9;++j) {
        assert(display.px[93+j][110]==buddy::MINT && display.px[93+j][115]==2);
        assert(display.px[133+j][45]==buddy::SKY && display.px[133+j][50]==2);
    }
    s.flags=0;
    display.render(s,now,false,80,false);
    assert(display.px[132][92]==buddy::GOLD && display.px[150][65]==buddy::MINT);
    puts("Screen, packet validation and wraparound passed");
    if (argc==2) {
        FILE* file=nullptr;
        fopen_s(&file,argv[1],"wb");
        if (!file) return 1;
        s.pct[0]=36; s.left[0]=8130; s.pct[1]=62; s.left[1]=296400;
        s.flags=1|buddy::LARGE_METERS; s.clock=40800;
        int states[]={art::ID_SHELL,art::ID_READ,art::ID_PATCH,art::ID_TEST,art::ID_DONE,art::ID_IDLE};
        for (int id:states) {
            if (id==art::ID_TEST) s.flags=1;
            if (id==art::ID_IDLE) s.flags=1|buddy::LARGE_METERS;
            s.state=id;
            for (int t=0;t<art::FRAMES;t++) {
                s.phase=t;
                display.render(s,now,id==art::ID_IDLE,-1,false);
                if (fwrite(display.px,1,sizeof(display.px),file)!=sizeof(display.px)) return 2;
            }
        }
        fclose(file);
    }
}
