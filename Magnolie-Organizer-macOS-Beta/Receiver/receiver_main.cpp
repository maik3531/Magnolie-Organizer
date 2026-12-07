// Refs #721. Package-time capability check; no pairing, playback or listener.
#include <cstdio>
#include <cstring>
#include <gst/gst.h>
#include "vendor/UxPlay/renderers/audio_renderer.h"

int magnolie_receiver_main(int argc, char *argv[]);

static bool load_factory(const char *name) {
    GstElementFactory *factory = gst_element_factory_find(name);
    if (!factory) return false;
    GstPluginFeature *loaded = gst_plugin_feature_load(GST_PLUGIN_FEATURE(factory));
    gst_object_unref(factory);
    if (!loaded) return false;
    gst_object_unref(loaded);
    return true;
}

static int check_runtime() {
    // This calls the same fixed profile check used by the real receiver:
    // AAC, ALAC, an eligible H.264 decoder and every pipeline factory. Merely
    // finding a registry entry is insufficient; the dynamic plugin must load.
    const bool codecs = gstreamer_init();
    // auto{audio,video}sink alone does not establish a native output. Load
    // actual macOS-capable factories without instantiating or starting them.
    const bool audio = codecs && load_factory("osxaudiosink");
    const bool video = codecs && (load_factory("glimagesink") || load_factory("osxvideosink"));
    gst_deinit();
    if (!codecs || !audio || !video) {
        std::fputs("{\"schemaVersion\":1,\"profile\":\"magnolie-airplay\",\"error\":\"media_runtime\"}\n", stdout);
        return 69;
    }
    std::fputs("{\"schemaVersion\":1,\"profile\":\"magnolie-airplay\",\"codecsVerified\":true,"
               "\"macOSOutputsVerified\":true,\"receiverStarted\":false}\n", stdout);
    return 0;
}

int main(int argc, char *argv[]) {
    // A check flag anywhere in a longer command must never fall through to a
    // network receiver. The package probe accepts exactly this single option.
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--magnolie-check-runtime") == 0) {
            if (argc != 2) {
                std::fputs("The AirPlay runtime check accepts no other arguments.\n", stderr);
                return 64;
            }
            return check_runtime();
        }
    }
    return magnolie_receiver_main(argc, argv);
}
