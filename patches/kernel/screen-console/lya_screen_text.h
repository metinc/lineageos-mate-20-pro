/* SPDX-License-Identifier: GPL-2.0 */
/* Bounded circular text model shared by the kernel and host tests. */
#define LYA_TEXT_ROWS 52U
#define LYA_TEXT_COLS 46U
#define LYA_RENDER_COLS (LYA_TEXT_COLS + 6U)

struct lya_text {
    char lines[LYA_TEXT_ROWS][LYA_TEXT_COLS];
    unsigned int numbers[LYA_TEXT_ROWS];
    unsigned int row, column, number, pending, wrapped;
};

typedef void (*lya_row_writer)(unsigned int row, const char *line,
                               unsigned int number, int latest);

static void lya_text_init(struct lya_text *t)
{
    unsigned int r, c;
    for (r = 0; r < LYA_TEXT_ROWS; r++) {
        t->numbers[r] = 0;
        for (c = 0; c < LYA_TEXT_COLS; c++)
            t->lines[r][c] = ' ';
    }
    t->row = t->column = t->number = t->pending = t->wrapped = 0;
}

static void lya_text_begin(struct lya_text *t, lya_row_writer draw)
{
    unsigned int c;
    if (t->number) {
        draw(t->row, t->lines[t->row], t->numbers[t->row], 0);
        t->row = (t->row + 1) % LYA_TEXT_ROWS;
    }
    if (++t->number == 100000)
        t->number = 1;
    t->numbers[t->row] = t->number;
    for (c = 0; c < LYA_TEXT_COLS; c++)
        t->lines[t->row][c] = ' ';
    t->column = 0;
    t->pending = 1;
}

static void lya_text_feed(struct lya_text *t, const char *s, unsigned int n,
                          lya_row_writer draw)
{
    unsigned int i;
    for (i = 0; i < n; i++) {
        unsigned char ch = s[i];
        if (ch == '\r')
            continue;
        if (ch == '\n' && t->wrapped) {
            t->wrapped = 0;
            continue;
        }
        if (!t->pending)
            lya_text_begin(t, draw);
        t->wrapped = 0;
        if (ch == '\n') {
            draw(t->row, t->lines[t->row], t->numbers[t->row], 1);
            t->pending = 0;
            continue;
        }
        if (ch == '\t')
            ch = ' ';
        else if (ch < 32 || ch > 126)
            ch = '?';
        t->lines[t->row][t->column++] = ch;
        if (t->column == LYA_TEXT_COLS) {
            draw(t->row, t->lines[t->row], t->numbers[t->row], 1);
            t->pending = 0;
            t->wrapped = 1;
        }
    }
    if (t->pending)
        draw(t->row, t->lines[t->row], t->numbers[t->row], 1);
}
