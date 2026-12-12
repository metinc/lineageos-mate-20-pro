/* SPDX-License-Identifier: GPL-2.0-only */
#define main run_dispatch_fixture
#include "ack-trustedcore-dispatch-test.c"
#undef main
#include <linux/kthread.h>
#include <linux/sched/task.h>
#include <openssl/evp.h>
#include "lya-trustedcore-exchange.h"
#include "lya-trustedcore-shadow.h"

#define MAGIC_SIZE 16
#define MAGIC_STRING "Trusted-magic"
#define CIPHER_KEY_BYTESIZE LYA_TC_AES_KEY_BYTES
#define IV_BYTESIZE LYA_TC_AES_BLOCK_BYTES
#define SCRAMBLING_NUMBER 3
#undef static_assert
#define static_assert(expression) _Static_assert(expression, #expression)
#include "installed-session-codec.inc"

struct task_struct model_current = { .pid = 77 };
struct mb_cmd_pack { unsigned int unused; };
static struct task_struct model_shadow = { .pid = 79 };
static bool model_shadow_ready;
static struct lya_tc_smc_frame model_shadow_frame;
static unsigned int model_dump_calls;
static u64 model_dump_reply;

struct task_struct *kthread_create(int (*fn)(void *), void *arg, const char *name, ...)
{
    assert(!model_shadow.fn && !strcmp(name, "lya-tc-shadow"));
    model_shadow.fn = fn;
    model_shadow.arg = arg;
    return &model_shadow;
}

void kthread_bind(struct task_struct *task, unsigned int cpu)
{
    assert(task == &model_shadow && cpu == 0);
}

bool kthread_should_stop(void) { return false; }
int kthread_stop(struct task_struct *task) { (void)task; assert(0); return 0; }
void cond_resched(void) { }
void *kzalloc(size_t bytes, unsigned int flags) { (void)flags; return calloc(1, bytes); }
void kfree_sensitive(void *p) { free(p); }

int wake_up_process(struct task_struct *task)
{
    assert(task == &model_shadow && !model_shadow_ready);
    model_shadow_ready = true;
    return 1;
}

static void run_shadow(void)
{
    assert(model_shadow_ready && model_shadow.fn && model_shadow.arg);
    assert(!model_shadow.fn(model_shadow.arg));
    model_shadow_ready = false;
    model_shadow.fn = NULL;
    model_shadow.arg = NULL;
}

void memzero_explicit(void *data, size_t bytes)
{
    volatile unsigned char *p = data;

    while (bytes--)
        *p++ = 0;
}

static int fixture_random(void *context, void *data, unsigned int bytes)
{
    (void)context;
    memset(data, 0x5a, bytes);
    return 0;
}

static int fixture_cbc(void *context, void *out, const void *in, unsigned int bytes,
    const unsigned char *key, const unsigned char *iv, bool encrypt)
{
    EVP_CIPHER_CTX *cipher = EVP_CIPHER_CTX_new();
    int written, tail;

    (void)context;
    assert(cipher);
    assert(EVP_CipherInit_ex(cipher, EVP_aes_256_cbc(), NULL, key, iv, encrypt));
    assert(EVP_CIPHER_CTX_set_padding(cipher, 0));
    assert(EVP_CipherUpdate(cipher, out, &written, in, bytes));
    assert(EVP_CipherFinal_ex(cipher, (unsigned char *)out + written, &tail));
    assert(written == (int)bytes && !tail);
    EVP_CIPHER_CTX_free(cipher);
    return 0;
}

void lya_tc_crypto_native_init(struct lya_tc_crypto_io *io)
{
    *io = (struct lya_tc_crypto_io){ .random = fixture_random, .cbc = fixture_cbc };
}

static void check_open_and_login_headers(const struct lya_tc_session *session,
    const struct lya_tc_crypto_io *crypto)
{
    struct session_secure_info secure = { .challenge_word = session->info.challenge_word };
    struct lya_tc_session_params opened;
    struct encryption_head login;
    static const unsigned char payload[] = {0x20, 0xff, 0x51, 0};
    unsigned char wire[LYA_TC_SESSION_WIRE_BYTES + 1];
    unsigned char plain[LYA_TC_SESSION_PLAIN_BYTES];

    memcpy(secure.crypto_info.key, session->info.crypto_info.key,
           sizeof(secure.crypto_info.key));
    memset(wire, 0xa5, sizeof(wire));
    assert(generate_encrypted_session_secure_params(&secure, wire,
        LYA_TC_SESSION_WIRE_BYTES - 1) == -EINVAL);
    assert(wire[0] == 0xa5);
    assert(!generate_encrypted_session_secure_params(&secure, wire, sizeof(wire)));
    assert(wire[LYA_TC_SESSION_WIRE_BYTES] == 0xa5);
    assert(!lya_tc_crypto_session(crypto, wire, LYA_TC_SESSION_WIRE_BYTES, plain,
                                  sizeof(plain), secure.crypto_info.key, NULL, false));
    memcpy(&opened, plain, sizeof(opened));
    assert(!memcmp(opened.head.magic, MAGIC_STRING, sizeof(MAGIC_STRING)));
    assert(opened.head.payload_len == sizeof(opened.payload));
    assert(opened.head.crc == crc32_le(0, &opened.payload, sizeof(opened.payload)));
    assert(opened.payload.ree2tee.challenge_word == session->info.challenge_word);
    secure.challenge_word = 0;
    assert(generate_encrypted_session_secure_params(&secure, wire, sizeof(wire)) == -EINVAL);

    memset(&login, 0xa5, sizeof(login));
    set_encryption_head(&login, payload, sizeof(payload));
    assert(!memcmp(login.magic, MAGIC_STRING, sizeof(MAGIC_STRING)));
    assert(!login.magic[14] && !login.magic[15]);
    assert(login.payload_len == sizeof(payload));
    assert(login.crc == crc32_le(0, payload, sizeof(payload)));
}

static void check_session_parameters(void)
{
    struct lya_tc_session session = {0};
    struct lya_tc_session_params reply = {0};
    struct lya_tc_crypto_io crypto;
    unsigned char plain[LYA_TC_SESSION_PLAIN_BYTES] = {0};
    unsigned char wire[LYA_TC_SESSION_WIRE_BYTES];
    __u32 challenge;

    memset(e.boot.root.key, 0x6a, sizeof(e.boot.root.key));
    assert(!lya_tc_exchange_prepare_session(&session, wire, sizeof(wire)));
    memcpy(&challenge, wire + offsetof(struct lya_tc_session_params, payload),
           sizeof(challenge));
    assert(challenge == 0x5a5a5a5a && challenge == session.info.challenge_word);

    memcpy(reply.head.magic, "Trusted-magic", sizeof("Trusted-magic"));
    reply.head.payload_len = sizeof(reply.payload);
    reply.payload.tee2ree.scrambling[0] = 0x12345678;
    reply.payload.tee2ree.crypto_info.key[0] = 0x43;
    reply.head.crc = crc32_le(0, &reply.payload, sizeof(reply.payload));
    memcpy(plain, &reply, sizeof(reply));
    lya_tc_crypto_native_init(&crypto);
    assert(!lya_tc_crypto_session(&crypto, plain, sizeof(plain), wire, sizeof(wire),
                                  e.boot.root.key, NULL, true));
    assert(!lya_tc_exchange_complete_session(&session, wire, sizeof(wire)));
    assert(session.phase == LYA_TC_SESSION_KEYS_READY);
    assert(session.info.scrambling[0] == 0x12345678);
    assert(session.info.crypto_info.key[0] == 0x43);
    check_open_and_login_headers(&session, &crypto);

    lya_tc_session_clear(&session);
    assert(!lya_tc_exchange_prepare_session(&session, wire, sizeof(wire)));
    reply.head.crc ^= 1;
    memcpy(plain, &reply, sizeof(reply));
    assert(!lya_tc_crypto_session(&crypto, plain, sizeof(plain), wire, sizeof(wire),
                                  e.boot.root.key, NULL, true));
    assert(lya_tc_exchange_complete_session(&session, wire, sizeof(wire)) == -EBADMSG);
    assert(session.phase == LYA_TC_SESSION_POISONED);
    assert(!session.info.challenge_word && !session.info.crypto_info.key[0]);
}

static int enter_with_wakeup(void *context, const struct lya_tc_smc_frame *frame,
    struct lya_tc_smc_reply *result)
{
    struct lya_tc_queue *queue = e.ring.queue;
    int ret;

    if (frame->x[0] == 0xb200000aU) {
        assert(frame->x[1] == 1);
        for (unsigned int i = 2; i < 8; i++)
            assert(!frame->x[i]);
        assert(!queue->smc_lock);
        model_dump_calls++;
        *result = (struct lya_tc_smc_reply){ .a = {model_dump_reply} };
        return 0;
    }
    if (frame->x[1] == LYA_TC_SMC_START_FIQSHD || frame->x[2] == (u64)model_shadow.pid) {
        assert(frame->x[0] == LYA_TC_TSP_REQUEST);
        model_shadow_frame = *frame;
        *result = (struct lya_tc_smc_reply){ .a = {0xb2000009, LYA_TC_SMC_EXIT_NORMAL} };
        return 0;
    }
    ret = enter(context, frame, result);
    if (!ret && e.scenario == WAIT_SCHED && e.calls == 1)
        assert(!smc_wakeup_ca(77));
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 2) {
        queue->out[0].context_id = 68;
        if (e.scenario == DONE) {
            queue->out[0].operation_phys = 0;
            queue->out[0].operation_h_phys = 0;
            queue->out[0].ret_val = 0xffff0000;
            queue->out[0].err_origin = 3;
        }
    }
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 4 &&
        !queue->out[0].context_id && e.scenario == DONE) {
        queue->out[0].context_id = 69;
        queue->out[0].err_origin = 3;
        queue->out[0].operation_phys = 0;
        queue->out[0].operation_h_phys = 0;
    }
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 4 &&
        queue->out[0].context_id == 67 && e.scenario == DONE) {
        queue->out[0].err_origin = 4;
        queue->out[0].ret_val = 0xffffffd4;
        queue->out[0].operation_phys = 0;
        queue->out[0].operation_h_phys = 0;
    }
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 0x123 &&
        e.scenario == DONE) {
        struct lya_tc_command response = queue->out[0];

        response.err_origin = 4;
        response.operation_phys = 0;
        response.operation_h_phys = 0;
        response.chksum = lya_tc_command_crc(&response) ^ 0x1234;
        queue->out[0] = response;
    }
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 0x62 &&
        e.scenario == DONE) {
        queue->out[0].err_origin = 4;
        queue->out[0].ret_val = 0xffff0000;
        queue->out[0].operation_phys = 0;
        queue->out[0].operation_h_phys = 0;
    }
    if (!ret && (queue->out_bitmap & 1) &&
        (queue->out[0].cmd_id == 0x5 || queue->out[0].cmd_id == 0x8 ||
         queue->out[0].cmd_id == 0x17)) {
        queue->out[0].operation_phys = 0;
        queue->out[0].operation_h_phys = 0;
    }
    if (!ret && (queue->out_bitmap & 1) && queue->out[0].cmd_id == 6 &&
        !queue->out[0].agent_id) {
        struct lya_tc_command response = queue->out[0];

        response.operation_phys = 0;
        response.operation_h_phys = 0;
        response.chksum = lya_tc_command_crc(&response) ^ 0x1234;
        queue->out[0] = response;
    }
    return ret;
}

static unsigned int token_cleans;
static bool fail_token_clean;
static unsigned long cleaned_start, cleaned_end;
static unsigned int native_token_cleans;

void dcache_clean_poc(unsigned long start, unsigned long end)
{
    assert(!preemption && start < end);
    cleaned_start = start;
    cleaned_end = end;
    native_token_cleans++;
}

static int clean_exchange_token(void *context, const void *token, unsigned int bytes)
{
    const unsigned char *expected = context;

    assert(!preemption && e.ring.queue->doing_bitmap);
    assert(!e.ring.queue->out_bitmap && token == expected && bytes == LYA_TC_TOKEN_BYTES);
    assert(expected[41] == LYA_TC_TOKEN_UNSYNCED);
    token_cleans++;
    return fail_token_clean ? -EIO : 0;
}

static int verify_exchange_payload(void *context, const struct lya_tc_command *request,
    const struct lya_tc_command *response)
{
    (void)context;
    assert(!preemption && request->dev_file_id == response->dev_file_id);
    if (request->operation_phys) {
        assert(request->operation_phys && request->operation_h_phys);
        assert(request->operation_phys == response->operation_phys);
        assert(request->operation_h_phys == response->operation_h_phys);
    }
    e.verifies++;
    return 0;
}

static int verify_agent_request(void *context, const struct lya_tc_command *request,
    const struct lya_tc_command *response)
{
    unsigned int *verified = context;

    assert(request->dev_file_id == response->dev_file_id);
    (*verified)++;
    return response->agent_id == 19 ? 0 : -EACCES;
}

static int handle_agent_request(void *context, const struct lya_tc_command *response)
{
    const unsigned int *verified = context;

    assert(*verified == 2 && response->agent_id == 19);
    return 0;
}

static int verify_shadow_request(void *context, const struct lya_tc_command *response)
{
    (void)context;
    return response->agent_id == 19 ? 0 : -EACCES;
}

static int handle_shadow_request(void *context, struct lya_tc_command *response)
{
    (void)context;
    (void)response;
    assert(0);
    return -EIO;
}

static void check_native_exchange_io(void)
{
    const struct lya_tc_command request = {
        .dev_file_id = 7,
        .operation_phys = 1, .operation_h_phys = 2,
        .login_data_phy = 3, .login_data_h_addr = 4, .login_data_len = 5,
        .params_phys = 6, .params_h_phys = 7,
    };
    struct lya_tc_command response = request;
    unsigned char token[LYA_TC_TOKEN_BYTES] = {0};
    unsigned int verified = 0;
    struct lya_tc_exchange_agent_io agents = {
        .context = &verified, .verify = verify_agent_request, .handle = handle_agent_request,
        .verify_shadow = verify_shadow_request,
    };
    struct lya_tc_dispatch_io io;

    assert(lya_tc_exchange_native_io(NULL, &io) == -EINVAL);
    assert(!lya_tc_exchange_native_io(&agents, &io));
    assert(!io.payload_clean(io.context, &request));
    assert(!io.queue_sync(io.context, true) && !io.queue_sync(io.context, false));
    assert(!io.reply_verify(io.context, &request, &response));
    response.operation_h_phys++;
    assert(io.reply_verify(io.context, &request, &response) == -EPROTO);
    response = request;
    response.login_data_len++;
    assert(io.reply_verify(io.context, &request, &response) == -EPROTO);
    response = request;
    response.params_phys++;
    assert(io.reply_verify(io.context, &request, &response) == -EPROTO);
    assert(!verified);
    response.ret_val = LYA_TC_PENDING2;
    assert(io.reply_verify(io.context, &request, &response) == -EACCES);
    response.agent_id = 19;
    assert(!io.reply_verify(io.context, &request, &response));
    assert(!io.agent(io.context, &response));
    assert(lya_tc_exchange_native_token_clean(NULL, token, sizeof(token) - 1) == -EINVAL);
    assert(!native_token_cleans);
    assert(!lya_tc_exchange_native_token_clean(NULL, token, sizeof(token)));
    assert(native_token_cleans == 1 && cleaned_start == (unsigned long)token);
    assert(cleaned_end == cleaned_start + sizeof(token));
}

static void check_mailbox_exchange(void)
{
    struct mb_cmd_pack pack = {0}, other = {0};
    struct lya_tc_session session = {0};
    struct lya_tc_bootstrap wrong_boot;
    unsigned char wire[LYA_TC_SESSION_WIRE_BYTES];
    unsigned char uuid[17] = {0};
    unsigned char token[LYA_TC_TOKEN_BYTES] = {1};
    const __u32 scrambling[] = { 0, 0x5678, 0x1234 };
    struct lya_tc_exchange_buffers buffers = {
        .uuid = uuid, .uuid_phys = 0x9000, .token = token, .token_phys = 0x9100,
        .scrambling = scrambling,
    };
    struct lya_tc_command cmd = {
        .cmd_id = 0x123, .dev_file_id = 45, .context_id = 67, .uuid_phys = 0x9000,
        .token_phys = 0x9100,
    };
    struct lya_tc_command open = { .cmd_id = 2, .dev_file_id = 45, .uuid_phys = 0x9000 };
    unsigned char global_uuid[17] = {1};
    const struct lya_tc_exchange_buffers global_buffers = {
        .uuid = global_uuid, .uuid_phys = 0x9000,
    };
    const struct lya_tc_smc_io smc = { .enter = enter_with_wakeup };
    const struct lya_tc_dispatch_io io = {
        .context = token, .payload_clean = clean, .queue_sync = sync_queue,
        .reply_verify = verify_exchange_payload,
        .agent = agent,
    };
    const struct lya_tc_shadow_io shadow_io = {
        .queue_sync = sync_queue, .verify_agent = verify_shadow_request, .agent = handle_shadow_request,
    };

    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -ENODEV);
    assert(lya_tc_exchange_prepare_session(&session, wire, sizeof(wire)) == -ENODEV);
    setup(FAIL_PAYLOAD);
    assert(lya_tc_exchange_request_dump() == -ENODEV && !model_dump_calls);
    model_dump_reply = LYA_TC_TSP_CRASH;
    assert(lya_tc_smc_request_dump(&smc) == -EIO && model_dump_calls == 1);
    model_dump_reply = 0;
    assert(smc_wakeup_ca(77) == -ENODEV);
    assert(smc_queue_shadow_worker(0x1234) == -ENODEV);
    assert(smc_shadow_exit(79) == -ENODEV);
    wrong_boot = e.boot;
    wrong_boot.queue = NULL;
    assert(lya_tc_exchange_bind(&wrong_boot, &e.ring, &e.secs, &smc, &io, &shadow_io,
                                clean_exchange_token, 4, 4, 10) == -EACCES);
    assert(lya_tc_exchange_bind(&e.boot, &e.ring, &e.secs, &smc, &io, &shadow_io,
                                clean_exchange_token, 4, 4, 10) == -EACCES);
    e.ring.auth = lya_tc_exchange_ring_auth;
    assert(!lya_tc_exchange_bind(&e.boot, &e.ring, &e.secs, &smc, &io, &shadow_io,
                                 clean_exchange_token, 4, 4, 10));
    assert(!lya_tc_exchange_request_dump() && model_dump_calls == 2);
    assert(lya_tc_exchange_bind(&e.boot, &e.ring, &e.secs, &smc, &io, &shadow_io,
                                clean_exchange_token, 4, 4, 10) == -EBUSY);
    check_session_parameters();
    assert(!smc_queue_shadow_worker(0));
    assert(!smc_shadow_exit(79));
    run_shadow();
    assert(model_shadow_frame.x[1] == LYA_TC_SMC_START_SHADOW && !model_shadow_frame.x[4]);
    assert(!smc_queue_shadow_worker(0x1234));
    assert(!smc_wakeup_ca(79));
    assert(!smc_shadow_exit(79));
    run_shadow();
    assert(model_shadow_frame.x[1] == LYA_TC_SMC_START_SHADOW && model_shadow_frame.x[4] == 0x1234);
    assert(smc_shadow_exit(79) == -ENOENT && smc_wakeup_ca(79) == -ENOENT);
    fiq_shadow_work_func(0);
    assert(!model_shadow_ready && !model_shadow.fn);
    assert(smc_shadow_exit(79) == -ENOENT);
    assert(model_shadow_frame.x[1] == LYA_TC_SMC_START_FIQSHD &&
           model_shadow_frame.x[2] == (u64)model_current.pid && !model_shadow_frame.x[4]);
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -EIO);
    assert(!model_current.refs && !e.ring.queue->in_bitmap && !e.calls);

    e.scenario = PENDING;
    assert(lya_tc_ring_enqueue(&e.ring, &cmd) == -EKEYREJECTED);
    buffers.token_phys++;
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -EACCES);
    buffers.token_phys--;
    buffers.scrambling = NULL;
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -EACCES);
    buffers.scrambling = scrambling;
    fail_token_clean = true;
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -EKEYREJECTED);
    assert(!model_current.refs && !e.ring.queue->in_bitmap && !e.calls);
    fail_token_clean = false;
    token[32] = 0;
    assert(!lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false));
    assert(cmd.ret_val == LYA_TC_PENDING && model_current.refs == 1);
    assert(e.ring.queue->in_bitmap == (1ULL << cmd.event_nr));
    assert(token[32] == 1);
    assert(!lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, true));
    assert(!cmd.ret_val && !model_current.refs && !e.ring.queue->in_bitmap);
    assert(token[32] == 2 && token_cleans == 3);

    e.scenario = WAIT_SCHED;
    e.calls = 0;
    assert(smc_wakeup_ca(77) == -ENOENT);
    unsigned char secboot_uuid[17] = {
        0, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8,
    };
    struct lya_tc_exchange_buffers secboot_buffers = buffers;
    struct lya_tc_command secboot = cmd;

    secboot_buffers.uuid = secboot_uuid;
    secboot.cmd_id = 6;
    secboot.operation_phys = 0x1a000;
    secboot.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&secboot, &pack, &secboot_buffers, false));
    assert(secboot.operation_phys == 0x1a000 && secboot.operation_h_phys == 1);
    assert(e.calls == 2 && !e.waits && !model_current.refs);
    assert(smc_wakeup_ca(77) == -ENOENT);

    e.scenario = PENDING;
    e.calls = 0;
    assert(!lya_tc_exchange_mailbox_command(&open, &pack, &global_buffers, false));
    assert(open.ret_val == LYA_TC_PENDING && open.context_id == 68);
    assert(!lya_tc_exchange_mailbox_command(&open, &pack, &global_buffers, true));
    assert(!open.ret_val && open.context_id == 68);
    assert(token_cleans == 4);

    e.scenario = DONE;
    open.context_id = 0;
    open.operation_phys = 0x16000;
    open.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&open, &pack, &global_buffers, false));
    assert(open.ret_val == 0xffff0000 && open.err_origin == 3);
    assert(open.operation_phys == 0x16000 && open.operation_h_phys == 1);

    struct lya_tc_command control = {
        .cmd_id = 6, .agent_id = 19, .dev_file_id = 45, .uuid_phys = 0x9000,
    };
    assert(lya_tc_exchange_mailbox_command(&control, &pack, &buffers, false) == -EACCES);
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    control.cmd_id = 7;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    control.agent_id = 0;
    assert(lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false) == -EACCES);
    control.cmd_id = 0x12;
    control.ret_val = 999;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    control.ret_val = 1000;
    assert(lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false) == -EACCES);
    control.cmd_id = 0x17;
    control.ret_val = 0;
    control.operation_phys = 0x17000;
    control.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    control.cmd_id = 0x8;
    control.operation_phys = 0x18000;
    control.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    control.cmd_id = 0x5;
    control.operation_phys = 0x19000;
    control.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    assert(control.operation_phys == 0x19000 && control.operation_h_phys == 1);

    e.power_calls = 0;
    control.cmd_id = 4;
    control.operation_phys = 0x1b000;
    assert(!lya_tc_exchange_mailbox_command(&control, &pack, &global_buffers, false));
    assert(!control.ret_val && control.context_id == 69);
    assert(control.operation_phys == 0x1b000 && control.operation_h_phys == 1);

    cmd.operation_phys = 0x1c000;
    cmd.operation_h_phys = 1;
    assert(!lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false));
    assert(!cmd.ret_val && cmd.err_origin == 4);
    assert(cmd.operation_phys == 0x1c000 && cmd.operation_h_phys == 1);

    struct lya_tc_command screen_info = cmd;

    screen_info.cmd_id = 0x62;
    assert(!lya_tc_exchange_mailbox_command(&screen_info, &pack, &buffers, false));
    assert(screen_info.ret_val == 0xffff0000 && screen_info.err_origin == 4);
    assert(screen_info.operation_phys == 0x1c000 && screen_info.operation_h_phys == 1);

    const unsigned char keymaster_uuid[17] = {
        0, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
    };
    struct lya_tc_exchange_buffers keymaster_buffers = buffers;
    struct lya_tc_command import = cmd;

    keymaster_buffers.uuid = keymaster_uuid;
    import.cmd_id = 4;
    assert(!lya_tc_exchange_mailbox_command(&import, &pack, &keymaster_buffers, false));
    assert(import.ret_val == 0xffffffd4 && import.err_origin == 4);
    assert(import.operation_phys == 0x1c000 && import.operation_h_phys == 1);
    assert(!lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false));
    assert(!cmd.ret_val && cmd.err_origin == 4);

    e.scenario = FAIL_VERIFY;
    assert(e.verifies == 17);
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, false) == -EOWNERDEAD);
    assert(e.verifies == 17);
    assert(e.ring.poisoned);
    assert(lya_tc_exchange_request_dump() == -EIO && model_dump_calls == 2);
    assert(smc_wakeup_broadcast() == -EIO);
    assert(lya_tc_exchange_mailbox_command(&cmd, &other, &buffers, false) == -EIO);
    assert(lya_tc_exchange_prepare_session(&session, wire, sizeof(wire)) == -EIO);
    assert(lya_tc_exchange_mailbox_command(&cmd, &pack, &buffers, true) == -EOWNERDEAD);
    cleanup();
}

int main(void)
{
    check_native_exchange_io();
    check_mailbox_exchange();
    puts("TRUSTEDCORE_MAILBOX_EXCHANGE_AND_NOTIFICATION_ROUTING_VERIFIED");
    return 0;
}
