#include "crypto_shim.h"
#include <openssl/evp.h>
#include <openssl/rand.h>
int host_random(uint8_t *out, int n) { return RAND_bytes(out,n); }
int host_pbkdf(const char *pw,int pwlen,const uint8_t *salt,int slen,int rounds,uint8_t *out,int olen) { return PKCS5_PBKDF2_HMAC(pw,pwlen,salt,slen,rounds,EVP_sha256(),olen,out); }
int host_gcm(int encrypt,const uint8_t *key,const uint8_t *iv,const uint8_t *aad,int alen,const uint8_t *in,int ilen,uint8_t *out,uint8_t *tag) {
 EVP_CIPHER_CTX *ctx=EVP_CIPHER_CTX_new(); if(!ctx)return 0;
 int n=0,m=0,ok=0;
 if(EVP_CipherInit_ex(ctx,EVP_aes_256_gcm(),0,key,iv,encrypt)!=1)goto done;
 if(EVP_CipherUpdate(ctx,0,&n,aad,alen)!=1)goto done;
 if(EVP_CipherUpdate(ctx,out,&n,in,ilen)!=1)goto done;
 if(!encrypt && EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_TAG,16,tag)!=1)goto done;
 if(EVP_CipherFinal_ex(ctx,out+n,&m)!=1)goto done;
 if(n+m!=ilen)goto done;
 if(encrypt && EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_GET_TAG,16,tag)!=1)goto done;
 ok=1;
 done: EVP_CIPHER_CTX_free(ctx); return ok;
}
