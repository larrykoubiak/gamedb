/* Private, single-file UADE frontend. Input is an already verified archive member.
 * 0 probes the song list, 1..n renders stereo PCM, -1..-n measures each tune. */
#include <uade/uade.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define RATE 44100
#define MAX_SIZE (32u * 1024 * 1024)

static struct uade_file *no_external_files(const char *name, const char *dir,
                                            void *context, struct uade_state *state)
{
    return NULL;
}

static int render(struct uade_state *state, const char *name, void *data, size_t size, int number)
{
    int measure = number < 0;
    if (number < -1024)
        return 1;
    if (measure)
        number = -number;
    if (uade_play_from_buffer(name, data, size, -1, state) != 1)
        return 1;
    struct uade_subsong_info songs = uade_get_song_info(state)->subsongs;
    if (songs.min < 0 || songs.max > 1024 || songs.cur < songs.min || songs.cur > songs.max)
        return 1;
    int count = songs.max - songs.min + 1;
    if (number < 0 || number > count || count > 1024)
        return 1;
    if (number && songs.min + number - 1 != songs.cur) {
        int wanted = songs.min + number - 1;
        if (uade_stop(state) || uade_play_from_buffer(name, data, size, wanted, state) != 1 ||
            uade_get_song_info(state)->subsongs.cur != wanted)
            return 1;
    }
    if (uade_get_sampling_rate(state) != RATE)
        return 1;
    /* A looping tune may never signal an end. Bound both the preview and probe. */
    size_t left = (number ? 240 : 10) * RATE * 4;
    size_t bytes = 0;
    int audible = 0;
    while (left) {
        int16_t pcm[8192];
        ssize_t got = uade_read(pcm, left < sizeof(pcm) ? left : sizeof(pcm), state);
        if (got < 0 || got % 4)
            return 1;
        if (got == 0)
            break;
        left -= got;
        bytes += got;
        if (!audible) {
            for (ssize_t i = 0; i < got / 2; i++)
                if (abs(pcm[i]) > 16) {
                    audible = 1;
                    break;
                }
        }
        if (!number && audible) {
            printf("%d %d\n", count, songs.cur - songs.min + 1);
            return 0;
        }
        if (number && !measure && fwrite(pcm, 1, got, stdout) != (size_t)got)
            return 1;
    }
    if (measure && audible)
        printf("%zu\n", bytes / 4);
    return !audible;
}

int main(int argc, char **argv)
{
    if (argc != 4)
        return 1;
    size_t size = strtoul(argv[2], NULL, 10);
    if (!size || size > MAX_SIZE)
        return 1;
    void *data = malloc(size);
    if (!data || fread(data, 1, size, stdin) != size)
        return 1;
    struct uade_config *config = uade_new_config();
    if (!config)
        return 1;
    uade_config_set_option(config, UC_ONE_SUBSONG, NULL);
    uade_config_set_option(config, UC_NO_CONTENT_DB, NULL);
    uade_config_set_option(config, UC_FREQUENCY, "44100");
    uade_config_set_option(config, UC_SILENCE_TIMEOUT_VALUE, "6");
    uade_config_set_option(config, UC_SUBSONG_TIMEOUT_VALUE, "240");
    struct uade_state *state = uade_new_state(config);
    free(config);
    if (!state)
        return 1;
    uade_set_amiga_loader(no_external_files, NULL, state);
    int status = render(state, argv[1], data, size, atoi(argv[3]));
    uade_cleanup_state(state);
    free(data);
    return status || fflush(stdout);
}
