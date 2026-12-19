#include <Arduino.h>
#include <Wire.h>
#include <Arduino_GFX_Library.h>
#include <NimBLEDevice.h>
#include <TouchDrvCSTXXX.hpp>
#include <XPowersLib.h>
#include "screen.h"

// Waveshare ESP32-C6-Touch-AMOLED-2.16 only. The C6 has no PSRAM.
constexpr int SDA_PIN=8, SCL_PIN=7, TOUCH_INT=5, TOUCH_RST=11, KEY=10;
constexpr char SERVICE[]="d7044110-3fc7-441b-9a5c-e2b3633ad517";
constexpr char WRITE_ID[]="d7044111-3fc7-441b-9a5c-e2b3633ad517";
constexpr char STATUS_ID[]="d7044112-3fc7-441b-9a5c-e2b3633ad517";

Arduino_ESP32QSPI bus(15, 0, 1, 2, 3, 4);
Arduino_CO5300 panel(&bus,GFX_NOT_DEFINED,0,480,480,0,0,0,0);
XPowersPMU pmu;
TouchDrvCST92xx touch;
bool powerOK, panelOK, touchOK;
volatile bool touchPending;
bool detail, charging;
int battery=-1;
int rotation=3;  // 270 degrees, buttons on top
// Firmware 1.0 rejects unknown packet flags. Advertise the layout option first.
constexpr uint8_t LAYOUT_SUPPORTED=4;
uint8_t powerStatus[4]={'O','K',255,LAYOUT_SUPPORTED};
NimBLECharacteristic* statusAttr;
QueueHandle_t inbox;
buddy::Sample sample;
buddy::Screen screen;
uint8_t previous[buddy::N][buddy::N];
uint16_t pixels[480*12];
uint32_t lastInput, lastPaint, lastPower, lastToggle;
bool dirty=true;

void IRAM_ATTR touched() { touchPending=true; }

void startDisplay() {
    Wire.begin(SDA_PIN,SCL_PIN);
    powerOK=pmu.begin(Wire,0x34,SDA_PIN,SCL_PIN);
    if (powerOK) {
        pmu.setALDO1Voltage(3300);
        pmu.setALDO2Voltage(3300);
        pmu.setALDO3Voltage(3300);
        pmu.setALDO4Voltage(3300);
        pmu.enableALDO1();
        pmu.enableALDO2();
        pmu.enableALDO4();
        // ALDO3 resets the panel on this board.
        pmu.enableALDO3(); delay(100);
        pmu.disableALDO3(); delay(100);
        pmu.enableALDO3(); delay(100);
        pmu.enableBattDetection();
        pmu.enableBattVoltageMeasure();
    }
    panelOK=panel.begin();
    if (panelOK) {
        bus.beginWrite();
        bus.writeC8D8(0xfe,0x20);
        bus.writeC8D8(0x19,0x10);
        bus.writeC8D8(0x1c,0xa0);
        bus.writeC8D8(0xfe,0);
        bus.endWrite();
        delay(20);
        panel.fillScreen(0);
        panel.setBrightness(160);
    }
    touch.setPins(TOUCH_RST,TOUCH_INT);
    touchOK=touch.begin(Wire,0x5a,SDA_PIN,SCL_PIN);
    if (touchOK) {
        touch.setMaxCoordinates(480,480);
        pinMode(TOUCH_INT,INPUT_PULLUP);
        attachInterrupt(TOUCH_INT,touched,FALLING);
    }
    pinMode(KEY,INPUT_PULLUP);
    memset(previous,0xff,sizeof(previous));
}

// Transfer even-aligned 12-pixel strips. Rotate during expansion, so even the
// largest repaint never requires a 480x480 frame in SRAM.
void paint() {
    if (!panelOK) return;
    for (int y=0;y<160;y+=4) {
        if (!memcmp(previous[y],screen.px[y],640)) continue;
        memcpy(previous[y],screen.px[y],640);
        for (int j=0;j<12;j++) for (int i=0;i<480;i++) {
            int k;
            switch (rotation) {
                case 0: k=j*480+i; break;
                case 1: k=i*12+11-j; break;
                case 2: k=(11-j)*480+479-i; break;
                default: k=(479-i)*12+j;
            }
            pixels[k]=art::rgb[screen.px[y+j/3][i/3]];
        }
        if (rotation%2)
            panel.draw16bitRGBBitmap(rotation==3 ? y*3 : 468-y*3,0,pixels,12,480);
        else
            panel.draw16bitRGBBitmap(0,rotation==0 ? y*3 : 468-y*3,pixels,480,12);
    }
}

class Receiver : public NimBLECharacteristicCallbacks {
    void onWrite(NimBLECharacteristic* attr, NimBLEConnInfo&) override {
        const auto v=attr->getValue();
        buddy::Sample next;
        if (next.load(v.data(),v.size(),millis())) xQueueOverwrite(inbox,&next);
    }
} receiver;

void updatePower() {
    if (powerOK) {
        battery=pmu.isBatteryConnect() ? pmu.getBatteryPercent() : -1;
        charging=pmu.isCharging();
        powerStatus[2]=battery<0 || battery>100 ? 255 : battery;
        powerStatus[3]=LAYOUT_SUPPORTED | (charging ? 1 : 0) | (pmu.isVbusIn() ? 2 : 0);
    }
    if (statusAttr) statusAttr->setValue(powerStatus,sizeof(powerStatus));
}

void startBLE() {
    inbox=xQueueCreate(1,sizeof(buddy::Sample));
    if (!inbox || !NimBLEDevice::init("Codex Buddy")) return;
    // Keep Windows' cached HID services for a previous firmware separate
    // from this GATT-only service. Use a fixed, per-board random-static ID.
    uint8_t addr[6];
    memcpy(addr,NimBLEDevice::getAddress().getVal(),sizeof(addr));
    addr[5]|=0xc0;
    addr[4]^=0x5a;
    if (NimBLEDevice::setOwnAddr(addr)) NimBLEDevice::setOwnAddrType(BLE_OWN_ADDR_RANDOM);
    auto* server=NimBLEDevice::createServer();
    server->advertiseOnDisconnect(true);
    auto* service=server->createService(SERVICE);
    service->createCharacteristic(WRITE_ID,NIMBLE_PROPERTY::WRITE,20)->setCallbacks(&receiver);
    statusAttr=service->createCharacteristic(STATUS_ID,NIMBLE_PROPERTY::READ,4);
    updatePower();
    server->start();
    auto* adv=NimBLEDevice::getAdvertising();
    adv->enableScanResponse(true);
    adv->addServiceUUID(SERVICE);
    adv->setName("Codex Buddy");
    adv->start();
}

void changePage() {
    detail=!detail;
    dirty=true;
    lastInput=lastToggle=millis();
}

int hexDigit(char c) {
    if (c>='0' && c<='9') return c-'0';
    if (c>='a' && c<='f') return c-'a'+10;
    if (c>='A' && c<='F') return c-'A'+10;
    return -1;
}

void command(char* msg) {
    if (!strcmp(msg,"INFO")) {
        Serial.printf("BUDDY:1 panel=%d power=%d touch=%d ble=%d heap=%u state=%s page=%d rotation=%d adv=%d peers=%d\n",
            panelOK,powerOK,touchOK,statusAttr!=nullptr,ESP.getFreeHeap(),
            sample.online(millis()) ? art::labels[sample.state] : "OFFLINE",detail,rotation,
            statusAttr && NimBLEDevice::getAdvertising()->isAdvertising(),
            statusAttr ? NimBLEDevice::getServer()->getConnectedCount() : 0);
    } else if (!strcmp(msg,"PAGE")) {
        changePage();
        Serial.printf("PAGE:%d\n",detail);
    } else if (!strcmp(msg,"SNAP")) {
        Serial.println("FRAME:160x160");
        Serial.write(&screen.px[0][0],sizeof(screen.px));
    } else if (!strncmp(msg,"CB:",3) && strlen(msg)==43) {
        uint8_t bytes[20];
        for (int i=0;i<20;i++) {
            int h=hexDigit(msg[3+2*i]), l=hexDigit(msg[4+2*i]);
            if (h<0 || l<0) return;
            bytes[i]=16*h+l;
        }
        if (sample.load(bytes,sizeof(bytes),millis())) {
            dirty=true;
            Serial.printf("OK:%02x%02x\n",powerStatus[2],powerStatus[3]);
        }
    }
}

void pollSerial() {
    static char line[64];
    static size_t n;
    while (Serial.available()) {
        char c=Serial.read();
        if (c=='\n') {
            line[n]=0;
            command(line);
            n=0;
        } else if (c!='\r' && n<sizeof(line)-1) line[n++]=c;
    }
}

void setup() {
    Serial.begin(115200);
    startDisplay();
    startBLE();
    lastInput=millis();
}

void loop() {
    if (inbox && xQueueReceive(inbox,&sample,0)==pdTRUE) dirty=true;
    pollSerial();
    uint32_t now=millis();
    if (now-lastPower>=3000) {
        updatePower();
        lastPower=now;
    }
    static bool held=false, keyDown=false;
    if (touchPending) {
        touchPending=false;
        int16_t x[5],y[5];
        bool down=touch.getPoint(x,y,5)>0;
        if (down && !held && now-lastToggle>240) changePage();
        held=down;
    }
    bool key=!digitalRead(KEY);
    if (key && !keyDown && now-lastInput>300) {
        rotation=(rotation+1)%4;
        memset(previous,0xff,sizeof(previous));
        lastInput=now;
        dirty=true;
    }
    keyDown=key;
    now=millis();
    if (sample.valid && !sample.online(now)) {
        sample.valid=false;
        detail=false;
        dirty=true;
    }
    bool dim=!sample.valid && now-lastInput>60000;
    static bool wasDim=false;
    if (dim!=wasDim && panelOK) {
        panel.setBrightness(dim ? 24 : 160);
        wasDim=dim;
    }
    if (dirty || now-lastPaint >= (dim ? 500 : 62)) {
        bool peek=sample.valid && now-lastToggle>30000 && now%300000>=285000;
        screen.render(sample,now,detail || peek,battery,charging);
        paint();
        dirty=false;
        lastPaint=now;
    }
    delay(5);
}
