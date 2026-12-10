# SPDX-License-Identifier: GPL-2.0-or-later
"""
Which blocks are on the keyboard's OLED, and on which rows (VIALRGB 0x55).

A layout is the first row of each block in wire order (OLED_B_*), or OLED_ROW_HIDDEN. The screen has 16
rows, fewer than all the blocks together, so showing a block can fail. A sequence is the same thing as a
top-to-bottom list of blocks and EMPTY rows, without the unused rows at the bottom.

pic_rows is the height of the user's picture, the one block whose size is a setting.
"""
from protocol.constants import OLED_BLOCK_ROWS, OLED_B_PICTURE, OLED_ROW_HIDDEN, OLED_SCREEN_ROWS

EMPTY = -1


def item_rows(item, pic_rows):
    if item == EMPTY:
        return 1
    return pic_rows if item == OLED_B_PICTURE else OLED_BLOCK_ROWS[item]


def rows_used(seq, pic_rows):
    return sum(item_rows(item, pic_rows) for item in seq)


def to_sequence(layout, pic_rows):
    starts = {row: block for block, row in enumerate(layout) if row != OLED_ROW_HIDDEN}
    seq = []
    row = 0
    while row < OLED_SCREEN_ROWS:
        seq.append(starts.get(row, EMPTY))
        row += item_rows(seq[-1], pic_rows)
    while seq and seq[-1] == EMPTY:
        seq.pop()
    return seq


def from_sequence(seq, pic_rows):
    layout = [OLED_ROW_HIDDEN] * len(OLED_BLOCK_ROWS)
    row = 0
    for item in seq:
        if item != EMPTY:
            layout[item] = row
        row += item_rows(item, pic_rows)
    return tuple(layout)


def show_block(seq, block, index, pic_rows):
    """ Sequence with the block put in at `index`, or None if it does not fit. If room is short, empty rows
    make way, the lowest first. """
    blocks = [item for item in seq if item != EMPTY] + [block]
    if rows_used(blocks, pic_rows) > OLED_SCREEN_ROWS:
        return None
    seq = list(seq)
    seq.insert(index, block)
    while rows_used(seq, pic_rows) > OLED_SCREEN_ROWS:
        del seq[len(seq) - 1 - seq[::-1].index(EMPTY)]
    return seq
