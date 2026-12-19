#pragma once
#include "atlas.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// No Arduino dependencies. The same renderer runs in the native regression test.
namespace buddy {
constexpr int N = 160;
constexpr uint8_t MINT = 10, GOLD = 11, RED = 12, SKY = 14, GRAY = 4, WHITE = 6;
constexpr uint32_t TIMEOUT_MS = 35000;
constexpr uint8_t LARGE_METERS = 4;

// Hundredths of the even burn rate. Negative means no usable time baseline.
constexpr uint32_t duration[2] = {5*3600, 7*86400};
inline int pace(int i, unsigned pct, uint32_t remaining) {
    if (!remaining || remaining >= duration[i] || pct>100) return -1;
    uint32_t elapsed=duration[i]-remaining;
    return int((pct*duration[i]+elapsed/2)/elapsed);
}

struct Sample {
    uint8_t state = art::ID_SLEEP;
    uint8_t pct[2] = {255,255};
    uint8_t flags = 0, phase = 0;
    uint32_t clock = 0, left[2] = {};
    uint32_t received = 0;
    bool valid = false;

    bool load(const uint8_t* p, size_t length, uint32_t now) {
        if (length != 20 || p[0] != 'C' || p[1] != 'B' || p[2] != 1 ||
            p[3] >= art::COUNT || p[7] >= art::FRAMES || p[6] > 7) return false;
        for (int i=4; i<6; i++) if (p[i] > 100 && p[i] != 255) return false;
        uint32_t times[3];
        memcpy(times, p+8, 12);   // ESP32-C6 is little endian.
        if (times[0] >= 86400) return false;
        state = p[3];
        pct[0] = p[4]; pct[1] = p[5];
        flags = p[6]; phase = p[7];
        clock = times[0]; left[0] = times[1]; left[1] = times[2];
        received = now;
        return valid = true;
    }

    bool online(uint32_t now) const { return valid && now - received < TIMEOUT_MS; }
};

// Each column is a seven-bit vertical mask. Digits, capitals and punctuation.
constexpr char alphabet[] = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ%:-.>_/";
constexpr uint8_t font[][5] = {
    {62,81,73,69,62},{0,66,127,64,0},{98,81,73,73,70},{34,65,73,73,54},
    {24,20,18,127,16},{39,69,69,69,57},{60,74,73,73,48},{1,113,9,5,3},
    {54,73,73,73,54},{6,73,73,41,30},
    {126,9,9,9,126},{127,73,73,73,54},{62,65,65,65,34},{127,65,65,34,28},
    {127,73,73,73,65},{127,9,9,9,1},{62,65,73,73,122},{127,8,8,8,127},
    {0,65,127,65,0},{32,64,65,63,1},{127,8,20,34,65},{127,64,64,64,64},
    {127,2,12,2,127},{127,4,8,16,127},{62,65,65,65,62},{127,9,9,9,6},
    {62,65,81,33,94},{127,9,25,41,70},{38,73,73,73,50},{1,1,127,1,1},
    {63,64,64,64,63},{31,32,64,32,31},{63,64,56,64,63},{99,20,8,20,99},
    {3,4,120,4,3},{97,81,73,69,67},
    {67,35,16,74,97},{0,54,54,0,0},{8,8,8,8,8},{0,96,96,0,0},
    {65,34,20,8,0},{64,64,64,64,64},{64,32,16,8,4}
};
static_assert(sizeof(font)/5 == sizeof(alphabet)-1);

struct Screen {
    uint8_t px[N][N];

    void rect(int x, int y, int w, int h, int color) {
        if (x < 0 || y < 0 || x+w > N || y+h > N || w <= 0 || h <= 0) return;
        for (int i=y; i<y+h; i++) memset(px[i]+x, color, w);
    }
    void text(int x, int y, const char* s, int color, int z = 1) {
        for (; *s; ++s, x+=6*z) {
            const char* f = strchr(alphabet, *s);
            if (!f) continue;
            for (int i=0; i<5; i++)
                for (int j=0; j<7; j++)
                    if (font[f-alphabet][i] & (1<<j)) rect(x+i*z,y+j*z,z,z,color);
        }
    }
    void center(int y, const char* s, int color, int z = 1) {
        text((N-(int(strlen(s))*6-1)*z)/2, y, s, color, z);
    }
    void robot(int index, int frame, int slots) {
        const auto* raw = art::frames[index][frame];
        int scale = slots ? 1 : 2;
        int x = (N-art::SIZE*scale)/2;
        int y = slots==1 ? 24 : 17;
        for (int i=0; i<art::SIZE*art::SIZE; ++i) {
            uint8_t color = i%2 ? raw[i/2] & 15 : raw[i/2] >> 4;
            if (color) rect(x+scale*(i%art::SIZE),y+scale*(i/art::SIZE),scale,scale,color);
        }
    }
    void bar(int x, int y, int w, int h, unsigned pct, int color) {
        rect(x,y,w,h,2);
        rect(x,y,(w*pct+50)/100,h,color);
        for (int n=1;n<10;n++) rect(x+n*w/10,y,1,h,0);
    }
    void paceMeter(int y, int rate, bool large, bool expanded) {
        if (rate<0) {
            center(y,"PACE UNAVAILABLE",GRAY);
            return;
        }
        int c=rate<100 ? MINT : rate>100 ? GOLD : WHITE;
        const char* label=rate<100 ? "UNDER" : rate>100 ? "OVER" : "ON";
        char buf[16];
        snprintf(buf,sizeof(buf),"%s%s",label,large ? " PACE" : "");
        text(14,y,buf,c);
        if (rate>=10000) strcpy(buf,">99X");
        else snprintf(buf,sizeof(buf),"%d.%02dX",rate/100,rate%100);
        text(146-6*strlen(buf),y,buf,c);
        int mid=large ? 92 : 79;
        int half=large ? 14 : 27;
        int tip=mid-half+((rate<200 ? rate : 200)*half+50)/100;
        int pad=expanded ? 1 : 2;
        rect(mid-half,y+pad,half*2+1,7-2*pad,2);
        rect(tip<mid ? tip : mid,y+pad,abs(tip-mid),7-2*pad,c);
        rect(mid,y,1,7,GRAY);
        rect(tip-1,y+pad-1,3,9-2*pad,c);
    }
    void meter(int i, int y, unsigned pct, uint32_t remaining, bool detail, bool expanded) {
        int c = pct >= 100 ? RED : pct >= 90 ? GOLD : i ? SKY : MINT;
        char buf[32];
        snprintf(buf,sizeof(buf),"%u%%",pct);
        if (!detail && !expanded) {
            text(14,y,i ? "7D" : "5H",WHITE);
            bar(32,y+1,84,5,pct,c);
            text(146-6*strlen(buf),y,buf,c);
            paceMeter(y+9,pace(i,pct,remaining),false,false);
            return;
        }
        text(14,y+(expanded ? 0 : 3),i ? "WEEKLY" : "5 HOURS",WHITE,expanded ? 2 : 1);
        text(146-12*strlen(buf),y,buf,c,2);
        bar(14,y+17,132,expanded ? (detail ? 10 : 9) : 8,pct,c);
        paceMeter(y+29,pace(i,pct,remaining),detail,expanded);
        if (!detail) return;
        unsigned mins = remaining/60 + !!(remaining%60);
        if (!mins) strcpy(buf,"RESET UNKNOWN");
        else if (mins >= 1440)
            snprintf(buf,sizeof(buf),"RESETS IN %uD %uH",mins/1440,mins/60%24);
        else snprintf(buf,sizeof(buf),"RESETS IN %uH %02uM",mins/60,mins%60);
        text(14,y+41,buf,GRAY);
    }
    void render(const Sample& s, uint32_t now, bool detail, int battery, bool charging) {
        memset(px,0,sizeof(px));
        bool live = s.online(now);
        uint32_t elapsed = live ? now-s.received : now;
        int step = ((live ? s.phase : 0) + elapsed/art::FRAME_MS) % art::FRAMES;
        int state = live ? s.state : art::ID_SLEEP;
        uint32_t sec = elapsed/1000;
        bool demo = live && (s.flags & 1);
        text(14,10,demo ? ">_ DEMO" : ">_ CODEX",demo ? GOLD : MINT);
        if (live) {
            unsigned wall = (s.clock+sec)%86400;
            char clock[12];
            snprintf(clock,sizeof(clock),"%02u:%02u",wall/3600,wall/60%60);
            text(92,10,clock,WHITE);
        }
        if (battery >= 0 && battery <= 100) {
            rect(129,10,15,7,GRAY);
            rect(144,12,2,3,GRAY);
            rect(130,11,13,5,0);
            rect(131,12,(battery*11+50)/100,3,charging ? MINT : battery <= 15 ? RED : WHITE);
        } else text(129,10,"USB",GRAY);

        int slots[2], n=0;
        if (live) for (int i=0;i<2;i++)
            if (s.pct[i] <= 100 && (!s.left[i] || s.left[i] > sec)) slots[n++]=i;
        bool big = live && detail && n;
        bool expanded = n && (s.flags & LARGE_METERS);
        if (!big) {
            for (int j=0; j<(expanded ? 13 : 23); j++) {
                int x=13+(j*47%134), y=26+(j*31%(expanded ? 34 : 78));
                rect(x,y,1,1,((j+step)%14 == 0) ? GRAY : 2);
            }
            robot(state,step,expanded ? n : 0);
            int c = state==art::ID_ERROR ? RED : (state==art::ID_ASK || state==art::ID_LIMIT) ? GOLD : WHITE;
            const char* label = live ? art::labels[state] : "OFFLINE";
            int labelY = expanded ? (n==2 ? 65 : 75) : (n==2 ? 110 : 112);
            center(labelY,label,c,n==2 || strlen(label)>11 ? 1 : 2);
            if (!live) center(137,"CONNECT USB OR BLE",GRAY);
            else if (!n) center(137,"AWAITING USAGE",GRAY);
        } else {
            rect(14,23,132,1,2);
            center(141,(s.flags & 2) ? "LAST KNOWN USAGE" : "CODEX USAGE",GRAY);
        }
        for (int j=0;j<n;j++) {
            int i=slots[j];
            int y = big ? (n==1 ? 56 : 29+55*j)
                        : expanded ? (n==1 ? 98 : 76+40*j) : (n==1 ? 132 : 120+18*j);
            meter(i,y,s.pct[i],s.left[i] ? s.left[i]-sec : 0,big || (expanded && n==1),expanded);
        }
    }
};
}  // namespace buddy
