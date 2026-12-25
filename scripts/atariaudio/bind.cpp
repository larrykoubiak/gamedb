#include "src/SndhRenderer.h"

static AtariAudioRenderer *player;
static int16_t block[11025];

extern "C" {
int load(const void *src, unsigned len) {
    player = SndhRenderer::Create(src, len, 44100);
    return player ? player->GetSongInfo().subsongCount : 0;
}
int first() {
    return player->GetSongInfo().defaultSubsong;
}
int select_tune(int tune) {
    if (tune < 1 || tune > player->GetSongInfo().subsongCount || !player->InitSubSong(tune))
        return -1;
    return player->GetSubsongDurationSample(tune);
}
int16_t *render(unsigned count) {
    if (count > 11025)
        return nullptr;
    player->AudioRender(block, count);
    return block;
}
void skip(unsigned count) {
    player->FastForward(count);
}
}
