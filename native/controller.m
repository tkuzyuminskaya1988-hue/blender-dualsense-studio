// The Blender UI polls Apple's normalized gamepad profile on its main thread.
#import <AppKit/AppKit.h>
#import <GameController/GameController.h>

typedef struct {
    float moveX, moveY, lookX, lookY, down, up;
    int slow, key, record, active;
} FlightInput;

static int read_pad(FlightInput *out, int *restart) {
    *out = (FlightInput){0};
    if (restart) *restart = 0;
    for (GCController *controller in GCController.controllers) {
        GCExtendedGamepad *pad = controller.extendedGamepad;
        if (![pad isKindOfClass:GCDualSenseGamepad.class]) continue;
        out->active = NSApp.isActive;
        if (out->active) {
            out->moveX = pad.leftThumbstick.xAxis.value;
            out->moveY = pad.leftThumbstick.yAxis.value;
            out->lookX = pad.rightThumbstick.xAxis.value;
            out->lookY = pad.rightThumbstick.yAxis.value;
            out->down = pad.leftTrigger.value;
            out->up = pad.rightTrigger.value;
            out->slow = pad.leftShoulder.isPressed;
            out->key = pad.buttonA.isPressed;
            out->record = pad.buttonX.isPressed;
            if (restart) *restart = pad.buttonY.isPressed;
        }
        return 1;
    }
    return 0;
}

int flight_read(FlightInput *out) {
    return read_pad(out, NULL);
}

typedef struct {
    FlightInput pad;
    int restart;
} FlightInputV2;

int flight_read_v2(FlightInputV2 *out) {
    return read_pad(&out->pad, &out->restart);
}
