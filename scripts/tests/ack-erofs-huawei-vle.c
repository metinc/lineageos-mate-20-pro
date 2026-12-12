/* Actual patched ACK mapping functions, supplied separately by the runner. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint64_t erofs_blk_t;
typedef uint64_t u64; typedef uint64_t erofs_off_t;
#define EFSCORRUPTED EUCLEAN
#define unlikely(x) (x)
#define DBG_BUGON(x) ((void)(x)) /* Matches CONFIG_EROFS_FS_DEBUG=n. */
#define erofs_err(sb,...) ((void)(sb))
#define le16_to_cpu(x) (x)
#define le32_to_cpu(x) (x)
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#include "huawei-vle.h"
#include "constants.h"
struct erofs_mount_opts { bool huawei_vle; };
struct erofs_sb_info { struct erofs_mount_opts opt; };
struct super_block { struct erofs_sb_info *s_fs_info; unsigned long s_blocksize; };
struct inode { struct super_block *i_sb; u64 i_size; };
struct erofs_inode { struct inode vfs; unsigned inode_isize,xattr_isize,z_lclusterbits;
 unsigned datalayout,z_advise,z_idata_size,z_tailextent_headlcn,z_algorithmtype[2];
 u64 nid,z_fragmentoff; };
#define EROFS_I(p) ((struct erofs_inode*)(p))
#define EROFS_I_SB(p) ((p)->i_sb->s_fs_info)
#define i_blocksize(p) ((p)->i_sb->s_blocksize)
#define erofs_iloc(p) (0ULL)
#define erofs_inode_in_metabox(p) false
#define erofs_pos(sb,p) ((void)(sb),(u64)(p)*4096)
#define erofs_blkoff(sb,p) ((p)&4095)
struct erofs_buf { int unused; };
struct erofs_map_blocks { struct erofs_buf buf; u64 m_la,m_pa,m_llen,m_plen;
 unsigned m_flags,m_algorithmformat; };
struct z_erofs_lcluster_index { u16 di_advise,di_clusterofs; union {uint32_t blkaddr;u16 delta[2];} di_u; };
static unsigned char indexes[65536];static size_t index_bytes;
static void *erofs_read_metabuf(struct erofs_buf *b,struct super_block *sb,u64 pos,bool box){
 (void)b;(void)sb;(void)box;
 if(pos<16 || pos-16+8>index_bytes)return (void*)(intptr_t)-EFSCORRUPTED;
 return indexes+pos-16;
}
static void erofs_unmap_metabuf(struct erofs_buf*b){(void)b;}
#include "recorder.h"
static int z_erofs_load_compact_lcluster(struct z_erofs_maprecorder*m,unsigned int lcn,bool ahead){
 (void)m;(void)lcn;(void)ahead;return -EOPNOTSUPP;
}
#include "mapping-under-test.c"
static struct erofs_sb_info sbi;
static struct super_block sb={&sbi,4096};
static struct erofs_inode vi;
static void setup(u64 size,bool legacy){
 memset(&vi,0,sizeof(vi));vi.vfs.i_sb=&sb;vi.vfs.i_size=size;vi.z_lclusterbits=12;
 vi.datalayout=EROFS_INODE_COMPRESSED_FULL;sbi.opt.huawei_vle=legacy;
}
static void record(unsigned n,u16 advise,u16 ofs,uint32_t pblk){
 struct z_erofs_lcluster_index idx={.di_advise=advise,.di_clusterofs=ofs,.di_u.blkaddr=pblk};
 memcpy(indexes+n*8,&idx,8);if(index_bytes<(n+1)*8)index_bytes=(n+1)*8;
}
static void controls(void){
 struct erofs_huawei_vle_index out,keep;unsigned long cases=0;
 assert(erofs_huawei_vle_super_valid(12,0,0));
 assert(!erofs_huawei_vle_super_valid(11,0,0));
 assert(!erofs_huawei_vle_super_valid(13,0,0));
 assert(!erofs_huawei_vle_super_valid(12,1,0));
 assert(!erofs_huawei_vle_super_valid(12,0,1));
 assert(!erofs_huawei_vle_super_valid(12,UINT_MAX,UINT_MAX));
 for(unsigned back=0;back<256;++back)for(unsigned ofs=0;ofs<4096;++ofs){
  unsigned tail=(back*13+ofs)&255,adv=(tail<<8)|((back>>4)<<4)|3,packed=((back&15)<<12)|ofs;
  assert(!erofs_huawei_vle_decode(adv,packed,back+17,12,&out));
  assert(out.head_distance==back && out.tail_distance==tail && out.clusterofs==ofs);++cases;
 }
 memset(&keep,0xa5,sizeof(keep));out=keep;
 assert(erofs_huawei_vle_decode(3,4096,0,12,&out) && !memcmp(&out,&keep,sizeof(out)));
 assert(erofs_huawei_vle_decode(7,0,0,12,&out) && !memcmp(&out,&keep,sizeof(out)));
 assert(erofs_huawei_vle_decode(3,0,0,11,&out) && !memcmp(&out,&keep,sizeof(out)));
 assert(erofs_huawei_vle_decode(65536,0,0,12,&out) && !memcmp(&out,&keep,sizeof(out)));
 assert(erofs_huawei_vle_decode(3,65536,0,12,&out) && !memcmp(&out,&keep,sizeof(out)));
 assert(!erofs_huawei_vle_decode(3,0,ULONG_MAX,12,&out));
 /* Standard head/nonhead records retain their mapping with the option off/on. */
 index_bytes=0;record(0,1,0,7);record(1,2,0,0x00010001);
 for(unsigned off=0;off<8192;off+=511){
  struct erofs_map_blocks a={.m_la=off},b={.m_la=off};setup(8192,false);
  assert(!z_erofs_map_blocks_fo(&vi.vfs,&a,EROFS_GET_BLOCKS_FIEMAP));setup(8192,true);
  assert(!z_erofs_map_blocks_fo(&vi.vfs,&b,EROFS_GET_BLOCKS_FIEMAP));
  assert(a.m_la==b.m_la && a.m_pa==b.m_pa && a.m_llen==b.m_llen && a.m_plen==b.m_plen);
 }
 index_bytes=0;record(0,0,0,9);setup(4096,false);
 struct erofs_map_blocks plain={0};assert(!z_erofs_map_blocks_fo(&vi.vfs,&plain,EROFS_GET_BLOCKS_FIEMAP));
 assert(plain.m_pa==9*4096 && plain.m_llen==4096);
 /* Without opt-in, full-index type3 remains the upstream HEAD2 interpretation. */
 record(0,0x0203,0,11);setup(4096,false);struct z_erofs_maprecorder m={.inode=&vi.vfs,.map=&plain};
 assert(!z_erofs_load_full_lcluster(&m,0) && m.type==Z_EROFS_LCLUSTER_TYPE_HEAD2);
 record(0,0x8003,0,11);setup(4096,true);
 assert(!z_erofs_load_full_lcluster(&m,0) && !m.partialref && m.type==Z_EROFS_LCLUSTER_TYPE_HEAD1);
 setup(4096,false);assert(!z_erofs_load_full_lcluster(&m,0) && m.partialref && m.type==Z_EROFS_LCLUSTER_TYPE_HEAD2);
 record(0,0x0103,4096,11);setup(4096,true);assert(z_erofs_load_full_lcluster(&m,0)==-EFSCORRUPTED);
 printf("PACKED_FIELD_CASES %lu; standard plain/head/nonhead and opt-in/rejection controls passed\n",cases);
}
int main(int argc,char**argv){
 assert(argc==4);controls();unsigned long long size=strtoull(argv[3],NULL,10);assert(size>0 && size<=1048576);FILE*f=fopen(argv[1],"rb");assert(f);index_bytes=fread(indexes,1,sizeof(indexes),f);assert(!ferror(f));fclose(f);
 assert(index_bytes==((size+4095)/4096)*8);setup(size,true);FILE*maps=fopen(argv[2],"w");assert(maps);u64 previous=UINT64_MAX;unsigned extents=0;
 /* Execute the actual kernel extent mapper for every byte of the golden file. */
 for(u64 pos=0;pos<vi.vfs.i_size;++pos){
  struct erofs_map_blocks map={.m_la=pos};assert(!z_erofs_map_blocks_fo(&vi.vfs,&map,EROFS_GET_BLOCKS_FIEMAP));
  assert(map.m_la<=pos && pos<map.m_la+map.m_llen && map.m_plen==4096 && map.m_algorithmformat==0);
  if(map.m_la!=previous){assert(map.m_la==pos);fprintf(maps,"%llu %llu %llu %llu\n",(unsigned long long)map.m_la,(unsigned long long)map.m_llen,(unsigned long long)map.m_pa,(unsigned long long)map.m_plen);previous=map.m_la;++extents;}
 }
 assert(!fclose(maps));printf("GOLDEN_BYTE_MAPPINGS %llu EXTENTS %u\n",size,extents);return 0;
}
