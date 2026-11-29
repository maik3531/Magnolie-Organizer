#include <stddef.h>
#include <stdint.h>
int host_random(uint8_t *out, int n);
int host_pbkdf(const char *pw, int pwlen, const uint8_t *salt, int slen, int rounds, uint8_t *out, int olen);
int host_gcm(int encrypt, const uint8_t *key, const uint8_t *iv, const uint8_t *aad, int alen, const uint8_t *in, int ilen, uint8_t *out, uint8_t *tag);
