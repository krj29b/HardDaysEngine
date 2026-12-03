# Architecture & Binary Format Specification

This document is the architecture and binary format specification for **HardDaysEngine**. Every
loader, decompressor, simulation rule, and renderer component in `src/harddaysengine/` is
implemented from this specification.

---

## 1. Amiga Disk Layout & OFS Filesystem

### 1.1 Standard DD Amiga OFS Geometry
Each original game disk is an 880 KiB double-density (DD) Amiga Old File System (`DOS\0`) floppy
image:
- **Total size:** `901,120` bytes (`1,760` blocks × `512` bytes/block; 80 cylinders × 2 heads ×
  11 sectors).
- **Boot block (blocks 0–1, 1,024 bytes):** Bytes `0..3` hold `"DOS\x00"`.
- **Root block (block 880):**
  - `+0x000`: `BE32` primary type = `2` (`T_HEADER`).
  - `+0x018` (`+24`): 72 `BE32` hash-table entries (block pointers, `0` = empty).
  - `+0x1B0` (`+432`): BCPL volume name (`uint8` length followed by ASCII bytes; all 3 original
    Moonstone disks have `" "` as their volume label).
  - `+0x1FC` (`+508`): `BE32` secondary type = `1` (`ST_ROOT`).
- **Hash function (case-insensitive AmigaDOS):**
  - Seed `h = len(name)`.
  - For each character `c`: fold `'a'..'z'` to uppercase (`c - 32`), then
    `h = ((h * 13 + c) & 0x7FF)`.
  - Bucket index = `h % 72` (stored at root/dir block offset `24 + bucket * 4`).
- **File header / directory block (512 bytes):**
  - `+0x000`: `BE32` primary type = `2` (`T_HEADER`).
  - `+0x004`: `BE32` own block key.
  - `+0x008`: `BE32` high sequence (count of data blocks in this header, up to 72).
  - `+0x010`: `BE32` first data block pointer.
  - `+0x018..+0x137`: 72 `BE32` data block pointers stored in **reverse order**: slot `71`
    (`+0x134`) is the 1st data block, slot `70` (`+0x130`) is the 2nd, down to slot `0` (`+0x018`).
  - `+0x144` (`+324`): `BE32` total file byte size.
  - `+0x1B0` (`+432`): BCPL filename (`uint8` length at `+432`, characters at `+433..`).
  - `+0x1F0` (`+496`): `BE32` next block in the same hash chain (`0` = end).
  - `+0x1F4` (`+500`): `BE32` parent directory block.
  - `+0x1F8` (`+504`): `BE32` extension block (`T_LIST = 16`) when the file exceeds 72 data blocks.
  - `+0x1FC` (`+508`): `BE32` secondary type: `0xFFFFFFFD` (`-3`, `ST_FILE`) for a regular file,
    `2` (`ST_USERDIR`) for a subdirectory.
- **OFS Data Block (512 bytes):**
  - `+0x000`: `BE32` primary type = `8` (`T_DATA`).
  - `+0x004`: `BE32` file header block key.
  - `+0x008`: `BE32` sequence number (`1, 2, ...`).
  - `+0x00C`: `BE32` data size in this block (`1..488`).
  - `+0x010`: `BE32` next data block pointer (`0` = end of file).
  - `+0x014`: `BE32` block checksum (sum of all 128 `BE32` words in the block wraps to `0`).
  - `+0x018..+0x1FF`: `488` bytes of payload data. Contiguous files can be read either by iterating
    the reversed pointer table across header/extension blocks or by following the `+0x010`
    `nextData` chain until `remaining == 0`.

### 1.2 Three-Disk Identification & Inventory
Because all three disks carry the blank volume label `" "`, each disk is identified by its unique
marker file(s), matched case-insensitively:

| Logical Disk | Default Filename | Marker File(s) | File Count | Contents Summary |
|---|---|---|---|---|
| **Disk A** | `Disk1.adf` | `program` **and** `mog` | 32 root + `s/startup-sequence` (33 total) | Executables `program` (60,472 B), `mog` (172,260 B), `nb` (6,428 B), `Crystal` (52 B); overworld & intro pictures (`bg1a..c.PIV`, `bg2..8.PIV`, `message.piv`, `mindscape`); intro/map cels (`au1.cel`, `co1.cel`, `da1.cel`, `dg1.cel`, `dw1.cel`, `ha1.cel`, `Klift1.CEL`, `li1.cel`, `ov1.cel`); tile maps (`co.stile`, `intro.stile`); font (`bold.f`); music (`music.cmp`, `vmusic.cmp`); and a 5-byte stub `kn1.ob`. |
| **Disk B** | `Disk2.adf` | `HE1.ob` | 88 root | Full knight cels `KN1..5.ob` (`KN1.ob` is 20,760 B); header cels `HE1..3.ob`; creature cels (`RATMEN1..2.CEL`, `TROGGAxe1..2.CEL`, `TROGGSpear1..2.CEL`, `TROLL1..2.CEL`); UI/FX cels (`blo.cel`, `ki.cel`, `po.cel`, `sel.cel`, `mi.c`, `Small.font`); `ch.piv`; `collide.hit` (8,360 B); `test` (198,745 B 9-picture pack); 56 `.t` arena files (`fo/gl/sw/wa` `1..8` and `l1..l6`); 7 `.a` sound banks (`he.a`, `kn.a`, `Ra.a`, `re.a`, `to.a`, `tr.a`, `wn.a`). |
| **Disk C** | `Disk3.adf` | `be1.c` | 91 root | Shares 60 identical files with Disk B (all 56 `.t` arena files, `he.a`, `KN5.ob`, `po.cel`, `sel.cel`); adds creature cels (`Balok1..3.CEL`, `Demon1..4.CEL`, `DRAGON1.CEL`, `DRAGON2.CEL`, `DRAGON5.CEL`, `Mudmen1..2.CEL`, `be1.c`, `be2.c`); place/ritual cels & pictures (`dice.cel`, `dice.piv`, `hea.piv`, `hen1.c`, `hen1.p`, `HighWood.PIV`, `mys.cel`, `mys.piv`, `tav.piv`, `WaterDeep.PIV`, `Wi1.C`, `WI1.P`, `WI2.P`); 6 `.a` sound banks (`ba.a`, `be.a`, `dr.a`, `Gu.a`, `mu.a`, `wz.a`). |

**Duplicate file resolution rule:** When indexing a combined directory across Disks A, B, and C,
filenames are normalized (trimmed of leading/trailing whitespace and case-folded). Note that Disk A
contains `" drag.cel"` with a leading space (`0x20`) in its BCPL name (`" drag.cel"`, 9 bytes) and
a 5-byte placeholder `kn1.ob` (`"hello"`), whereas Disk B contains the real 20,760-byte `KN1.ob`.
When the same normalized filename exists on multiple disks, the **largest** entry wins.

---

## 2. Compression Algorithms

### 2.1 Moonstone LZSS Forward Stream
Used by Pictures (`.piv`, `.p`, `mindscape`, `test`), Cels (`.cel`, `.ob`, `.c`, `.f`, `.font`),
Arena `.t` blobs, and Audio `.a` sample banks.

- **Input:** `src[0..packed_size]` (and optional `max_output` cap when the caller allocates a fixed
  buffer).
- **Control flow:**
  1. While `src_pos < packed_size` (and `out_pos < max_output` if bounded):
  2. Read 1 flag byte `flags = src[src_pos++]`.
  3. Process 8 items from bit 7 (MSB, mask `0x80`) down to bit 0 (LSB, mask `0x01`), checking
     `src_pos < packed_size` before each item:
     - **Bit == 0 (Literal):** Copy 1 byte `out[out_pos++] = src[src_pos++]`.
     - **Bit == 1 (Back-reference):** Read big-endian 16-bit word
       `word = (src[src_pos] << 8) | src[src_pos + 1]`; `src_pos += 2`.
       - Match length: `count = 34 - (word >> 11)` (5 high bits -> range `3..34` bytes).
       - Lookback distance: `distance = word & 0x07FF` (11 low bits -> range `0..2047` bytes).
       - Copy `count` bytes forward **one byte at a time** (overlapping ranges where `distance < count`
         repeat the newly written bytes; `distance == 0` copies the current output byte onto itself
         and advances `out_pos` by `count`).

### 2.2 Rob Northen RNC Method 1 Backward Stream (`RNC\x01`)
Used by `music.cmp` (`88,187` B -> `123,228` B, 4-channel `FLT4` module) and
`vmusic.cmp` (`59,154` B -> `87,792` B, 4-channel `FLT4` module) on Disk A.
This is the early **backward stream** variant of RNC1 (distinct from later forward Huffman RNC1).

- **12-byte Header:**
  - `+0`: `BE32` magic = `0x524E4301` (`"RNC\x01"`).
  - `+4`: `BE32` `unpacked_size`.
  - `+8`: `BE32` `packed_size` (byte length of compressed stream starting at `+12`).
- **Pointers:**
  - `read_ptr` starts at `12 + packed_size` (one past the last compressed byte) and decrements
    toward `12`.
  - `write_ptr` starts at `unpacked_size` (one past the last output byte) and decrements toward `0`.
- **MSB-first Sentinel-Bit Backward Reader (`BitReader`):**
  - Initialized by reading one byte: `bits = src[--read_ptr]`.
  - To extract 1 bit:
    - `is_set = (bits & 0x80) != 0`
    - `bits = (bits << 1) & 0xFF`
    - If `bits != 0`: return `is_set`.
    - When `bits == 0` (the sentinel bit `1` was just shifted out into `is_set`), read
      `next_byte = src[--read_ptr]`, set `bits = ((next_byte << 1) | 1) & 0xFF`, and return
      `(next_byte & 0x80) != 0`.
  - To extract `n` bits (`n >= 1`): shift `n` single bits MSB-first into `result`.
- **Main Decompression Loop:**
  1. **Literal run (`copy_literals`):**
     - Read 1 bit. If `0`, literal count = `0`.
     - If `1`, read 1 more bit:
       - If `0`, literal count = `1`.
       - If `1`, step `s` from `3` down to `0` across bit widths `(10, 3, 2, 2)` and bases
         `(14, 7, 4, 1)` (indexed by `s`, so `s = 3` reads `2` bits with base `1` first):
         read `width[s]` bits into `v`; if `s == 0` or `v != (1 << width[s]) - 1`, set
         `count = base[s] + v + 1` and stop cascading.
     - Copy `count` literal bytes backwards: `out[--write_ptr] = src[--read_ptr]`.
  2. **Termination check:** If `read_ptr <= 12`, stop.
  3. **Match length (`read_length`):**
     - Start with `step = 3`; while `get_bit() == 1`, decrement `step` (breaking if `step < 0`).
     - Set `idx = step + 1` (`0..4`), with extra-bit widths `(10, 2, 1, 0, 0)` and bases
       `(10, 6, 4, 3, 2)`: `length = base[idx] + get_bits(width[idx])` (`2..1033`).
  4. **Match offset (`read_offset`):**
     - If `length == 2`:
       - Read 1 bit: if `0`, `offset = get_bits(6)`; if `1`, `offset = 64 + get_bits(9)`.
     - If `length > 2`:
       - Start with `step = 1`; while `get_bit() == 1`, decrement `step` (breaking if `step < 0`).
       - Set `idx = step + 1` (`0..2`), with widths `(12, 5, 8)` and bases `(0x120, 0x000, 0x020)`:
         `offset = base[idx] + get_bits(width[idx])`.
  5. **Backward match copy:**
     - Let `last = length - 1`. Set `copy_ptr = (write_ptr + offset + last)` if `offset != 0` else
       `write_ptr + 1`.
     - Repeat `last + 1` times: `out[--write_ptr] = out[--copy_ptr]`.

---

## 3. Graphics Formats

### 3.1 Full-Screen Pictures (`.piv`, `.p`, `mindscape`, and `test`)
Every full-screen picture decodes to a **320 × 200** planar image (`40` bytes/row × `200` rows =
`8,000` bytes per bitplane), with bitplanes stored **non-interleaved** (all 8,000 bytes of plane 0,
followed by all 8,000 bytes of plane 1, etc.).

- **On-disk Layout:**
  - `+0`: `BE16` `planes` (`4` or `5` in all original files).
  - `+2`: `BE32` `packed_size` (byte length of the LZSS stream following the palette).
  - `+6`: Palette table of `16` `BE16` words (`32` bytes when `planes == 4`) or `32` `BE16` words
    (`64` bytes when `planes > 4`).
  - `+6 + palette_bytes`: LZSS compressed stream of `packed_size` bytes, which decompresses to
    `planes * 8,000` bytes (`32,000` bytes for 4 planes; `40,000` bytes for 5 planes).
- **12-bit Amiga Palette Word Decoding:**
  - Given raw big-endian word `raw_word`:
    - If `raw_word & 0x8000` (bit 15 set): `cell_word = raw_word & 0x7FFF`.
    - Else (bit 15 clear): `cell_word = (raw_word << 1) & 0xFFFF` (doubles each 3-bit channel
      nibble into 4-bit OCS range).
  - The low 12 bits of `cell_word` (`0x0RGB`) give 4-bit red, green, and blue channels:
    - `r4 = (cell_word >> 8) & 0xF`, `g4 = (cell_word >> 4) & 0xF`, `b4 = cell_word & 0xF`.
    - 8-bit sRGB expansion: `r8 = r4 * 17`, `g8 = g4 * 17`, `b8 = b4 * 17` (`0x00..0xFF`).
- **Bitplane-to-Indexed Conversion:**
  - For pixel `(x, y)` with `0 <= x < 320`, `0 <= y < 200`:
    - Byte offset within each plane: `byte_idx = y * 40 + (x >> 3)`.
    - Bit mask within that byte: `bit_mask = 0x80 >> (x & 7)` (MSB is leftmost pixel).
    - Palette index: $\sum_{p=0}^{\text{planes}-1} \left(\text{bit}_{p}(x, y) \ll p\right) \in [0, 2^{\text{planes}}-1]$.
- **Multi-Picture Pack `B/test` (`198,745` bytes):**
  - Concatenation of **9** complete pictures (each with its own `planes + packed_size + palette + LZSS`
    header and body) used by `mog` for combat HUD, region tile sheets, victory, and defeat screens.
  - Exact byte sizes of the 9 packed pictures (`dbf_count + 1`):
    1. Picture 0 (`0..22871`, `22,872` B): Forest/Glen foreground/object tile sheet (`5` planes; `BUF_B` for `0x0300` in regions 0 & 1) and HUD/knight palette source.
    2. Picture 1 (`22872..43680`, `20,809` B): Shared main tile sheet (`5` planes; `SCREEN_B` for non-`0x0300` opcodes across all 4 regions).
    3. Picture 2 (`43681..61688`, `18,008` B): Swamp foreground/object tile sheet (`5` planes; `BUF_B` for `0x0300` in region 2).
    4. Picture 3 (`61689..76621`, `14,933` B): Wasteland foreground/object tile sheet (`5` planes; `BUF_B` for `0x0300` in region 3).
    5. Picture 4 (`76622..102114`, `25,493` B): Forest (`fo`, region 0) base backdrop (`5` planes).
    6. Picture 5 (`102115..123046`, `20,932` B): Wasteland (`wa`, region 3) base backdrop (`5` planes).
    7. Picture 6 (`123047..142512`, `19,466` B): Swamp (`sw`, region 2) base backdrop (`5` planes).
    8. Picture 7 (`142513..163413`, `20,901` B): Glen (`gl`, region 1) base backdrop (`5` planes).
    9. Picture 8 (`163414..198744`, `35,331` B): Combat Death / Defeat screen (`5` planes).
  - Note: Computing `6 + (32 if planes == 4 else 64) + packed_size` for each picture yields the
    exact same offsets sequentially without needing hardcoded sizes.

### 3.2 Sprite & Cel Family (`.cel`, `.ob`, `.c`, `.f`, `.font`)
All five extensions share the identical binary container format:
- **10-byte File Header:**
  - `+0`: `BE16` `frame_count` (`N`).
  - `+2`: `BE32` `packed_size` (byte length of the LZSS stream starting at `10 + 10 * N`).
    *(In memory, the Amiga loader overwrites `+2` with the runtime base address of the decoded
    plane data.)*
  - `+6`: `BE32` `unpacked_bits` (`8 * unpacked_byte_size`, so `unpacked_size = unpacked_bits >> 3`).
- **Frame Directory (`N` entries × 10 bytes, at offsets `10 .. 10 + 10 * N - 1`):**
  - `+0`: `BE32` `data_offset` — byte offset into the decompressed plane buffer where this frame's
    planes begin.
  - `+4`: `BE16` `width` — frame width in pixels (`0` indicates an empty/placeholder frame).
  - `+6`: `BE16` `height` — frame height in scanlines (`0` indicates an empty/placeholder frame).
  - `+8`: `uint8` `hot_and_flags`:
    - High nibble (`hot_and_flags >> 4`, `0..15`): horizontal alignment shift subtracted from
      screen `X` before blitting (`draw_x = x - (hot_and_flags >> 4)`).
    - Bit 0 (`hot_and_flags & 1`): orientation flag. Always `1` on disk (unflipped). When flipped
      horizontally in memory, bit 0 becomes `0` and the high nibble is replaced by
      `((aligned16 - width) & 0xF) << 4`, where `aligned16 = (width + 15) & ~15`.
  - `+9`: `uint8` `plane_bits` — 5-bit bitmask (`0x00..0x1F`) indicating which of bitplanes `0..4`
    are stored for this frame.
- **Decompressed Frame Plane Data:**
  - Word-aligned row stride: `row_bytes = ((width + 15) >> 4) * 2` (16-pixel / 2-byte word boundary).
  - Single plane size: `plane_size = row_bytes * height`.
  - For each bit `p` in `0..4`:
    - If `(plane_bits >> p) & 1 == 1`: the next `plane_size` bytes at `data_offset` contain bitplane
      `p` (top-to-bottom, left-to-right MSB-first within each 16-bit word).
    - If `(plane_bits >> p) & 1 == 0`: bitplane `p` is all zeroes (`0`) for every pixel in the frame.
  - **Transparency & Cookie-Cut Mask:** Palette index `0` is always transparent. The 1-bit opacity
    (cookie-cut / hurtbox) mask of a frame is the bitwise OR of all present bitplanes over the
    `width × height` pixel grid.
  - **Horizontal Mirroring:** Reverses the bits of each `row_bytes` scanline across the full
    16-bit-aligned width `aligned16 = row_bytes * 8`. Because `width` may be smaller than
    `aligned16`, reversing across `aligned16` shifts the visible `width` pixels right by
    `aligned16 - width` pixels; updating `hot_x = aligned16 - width` ensures `x - hot_x` re-aligns
    the mirrored sprite's left edge with `x`.

### 3.3 Screen-Wipe Tile Maps (`.stile`) & Fonts (`bold.f`, `Small.font`)
- **`.stile` (`co.stile`, `intro.stile` on Disk A, `960` bytes each):**
  - Uncompressed array of `480` `BE16` words representing a 10 × 8 grid of 32 × 25 pixel blocks
    across 6 wipe steps (`6 * 80 = 480`, or 480 tile descriptors).
  - For each word `code`: `pic_idx = code // 80` selects source picture `0..2`, and
    `tile_idx = code % 80` selects the block at `tile_x = (tile_idx % 10) * 32`,
    `tile_y = (tile_idx // 10) * 25`.
- **`bold.f` (Disk A, `381` B) & `Small.font` (Disk B, `1,834` B):**
  - Standard Cel containers (`bold.f` has 1 frame of 1-plane glyph strip loaded into a 1,024-byte
    buffer of 128 × 8-byte ASCII glyphs starting at `'!' = 33`; `Small.font` has 59 frames of 8×8
    glyphs for ASCII `0x20..0x5A` with `plane_bits = 0x0F`).

---

## 4. Arena & Combat Data: Hitboxes, Hurtboxes, & `.t` Layouts

### 4.1 Coordinate System & 2.5D Depth Sorting
- **Virtual Screen Resolution:** `320 × 200` active playfield inside a `320 × 256` PAL display frame
  (in combat, rows `0..199` hold the arena and HUD; `program` and `mog` clip blits to `0..319`
  horizontally and `0..199` vertically).
- **Entity Coordinates (`Actor` / `Job`):**
  - `x` (`int16`): Horizontal position in pixels (arena walk bounds `10 .. 320` after facing offset
    `±25`).
  - `depth` (`int16`, screen ground $Y$ baseline): Clipped to `30 .. 155` (`0x1E .. 0x9B`).
  - `height` (`int16`): Altitude relative to ground (`0` on ground, negative when airborne, so
    screen projection is `screen_y = depth + height + dy`).
- **Depth Proximity Gate:**
  - Two jobs can hit or physically block each other in depth only when
    $|\text{depth}_A - \text{depth}_B| \le 10$.
- **Painter's Algorithm Draw Order:**
  - Active combat jobs (`0..9`) are sorted each frame by ascending ground depth (`depth`) so smaller
    values (farther back) draw first and larger values (closer to camera) draw last.

### 4.2 Hurtboxes vs. Weapon Hitboxes (`collide.hit` & Cel Bitplane Masks)
HardDaysEngine uses an asymmetric **point-against-bitplane** collision model (`sim/fight_contact.py`):

1. **Defender Hurtboxes (Green Overlay in Inspector):**
   - There is no separate hurtbox file. When a combat script executes a cel draw instruction
     (`opcode $00..$1F`, 6 bytes: `[slot_op, frame, dy_s8, flags, dx_be16]`), bit 0 of `flags`
     (`flags & 0x01`) registers the drawn cel `(cel, frame, screen_x, screen_y)` in the job's own
     **Hurt List** (`job.hurt`).
   - In addition, any drawn cel without `flags & 0x40` expands the actor's union screen bounding box
     `[box_min_x, box_max_x] × [box_min_y, box_max_y]` (`Knight` offsets `+58, +60, +112, +114`),
     which movement blocking uses for body-to-body separation.
   - During `contact_test`, the defender's hurt surface is the **cel frame's bounding rectangle**
     `[def_x, def_x + cel_w) × [def_y, def_y + cel_h)` **combined with the pixel-accurate non-zero
     bitplane mask** of that cel frame (a point hits only if `0 <= local_x < cel_w`,
     `0 <= local_y < cel_h`, and at least one stored bitplane has bit `1` at `(local_x, local_y)`).

2. **Attacker Weapon Hitboxes / Attack Point Sets (`B/collide.hit`, Red Overlay in Inspector):**
   - When a combat script executes a cel draw instruction with bit 1 of `flags` (`flags & 0x02`),
     it registers `(cel, frame, screen_x, screen_y)` in the job's own **Attack List**
     (`job.attack`).
   - `collide.hit` (`8,360` bytes on Disk B) is an ASCII text file defining per-frame weapon attack
     points for 14 cel sets: `kn4`, `TroggSpear2`, `TroggAxe2`, `Ratmen1`, `Mudmen1`, `Balok1`,
     `Dragon1`, `Dragon2`, `Dragon5`, `be1`, `Demon2`, `Demon3`, `Troll1`, `Troll2`.
   - **On-disk ASCII Grammar:**
     - Each section starts with a line containing the cel stem name (e.g. `kn4`), terminated by LF
       (`0x0A`).
     - Followed by one record per cel frame (indexed `0, 1, 2, ...`) until the 2-character sentinel
       `99`:
       - **Empty frame (`00`):** `"00\n"` (3 bytes: `'0'`, `'0'`, separator) -> emits 1 byte `0x00`
         (`count = 0`).
       - **Populated frame (`01`..`98`):**
         `"<count:2d> <type:2d> <x0:3d> <y0:3d> ... <x_{n-1}:3d> <y_{n-1}:3d>\n"`
         (where each separator is 1 byte, and each coordinate is a 3-digit zero-padded decimal
         integer `000..255` relative to the cel's top-left corner).
       - **End of section (`99`):** `"99\n"` terminates the current cel's frame list; the next line
         (if any) starts the next cel section name.
   - **Decoded Binary Record per Populated Frame (`4 + 2 * count` bytes):**
     - `count` (`uint8`): number of attack points (`1..98`).
     - `hit_type` (`uint8`): attack classification byte (`01` in original sets).
     - `max_x` (`uint8`): $\max_{i} x_i$ (bounding-box width of the attack points).
     - `max_y` (`uint8`): $\max_{i} y_i$ (bounding-box height of the attack points).
     - `points[count]`: pairs of `(x_i: uint8, y_i: uint8)` in cel-local coordinates (`0..cel_w-1`,
       `0..cel_h-1` in unflipped orientation).
   - **Contact Test Algorithm:**
     - If the attacker's cel frame is horizontally mirrored, the coarse attack box $X$ origin is
       shifted to `att_x + cel_w - max_x`.
     - **Step 1 (Coarse AABB Overlap):** Check 1D overlap of `[def_x, def_x + cel_w]` with
       `[att_box_x, att_box_x + max_x]` and `[def_y, def_y + cel_h]` with `[att_y, att_y + max_y]`.
     - **Step 2 (Per-Point Bitplane Test):** For each point `(px, py)` in the frame's hit record:
       - Compute screen coordinates `(gate_x, cy)`, reflecting `px` as `att_x + cel_w - px` when
         the attacker cel is mirrored (otherwise `att_x + px`), and `cy = att_y + py`.
       - If `(gate_x, cy)` lies strictly inside `[def_x, def_x + cel_w) × [def_y, def_y + cel_h)`,
         test the defender frame mask at `(gate_x - def_x, cy - def_y)` in the defender's current
         orientation (enforcing strict `0 <= x < cel_w` and `0 <= y < cel_h` with no scanline
         wraparound). The first opaque pixel registers a hit at `(gate_x, cy)`.

### 4.3 Arena `.t` Files (`56` files on Disks B & C)
Arena layout files are named `<region><index>.t` (`fo1..8.t`, `gl1..8.t`, `sw1..8.t`, `wa1..8.t`
for normal sites; `fol1..6.t`, `gll1..6.t`, `swl1..6.t`, `wal1..6.t` for Lair sites).
- **Container:** LZSS blob (`BE32 packed_size` followed by an LZSS stream).
- **Decompressed Payload Structure:**
  1. **Obstacle Wall Segment Table (at offset `+0`):**
     - `+0`: `BE16` `segment_count` (`N`).
     - `+2 .. +2 + 8 * N`: `N` records of 8 bytes each:
       - `+0`: `BE16` `x1` (left $X$ boundary of horizontal wall segment).
       - `+2`: `BE16` `x2` (right $X$ boundary of horizontal wall segment).
       - `+4`: `BE16` `y` (depth $Z$ line of the obstacle).
       - `+6`: `BE16` `unused` (padding / reserved word).
     - Used by the obstacle probe of a walking fighter (exact test in §10.19).
  2. **Arena Background Tile Compositor Script (`2,400` bytes / `0x960` bytes following the obstacle table):**
     - Initial canvas: copied from the region's base backdrop in `B/test` (`test[4]` for region 0 Forest,
       `test[7]` for region 1 Glen, `test[6]` for region 2 Swamp, `test[5]` for region 3 Wasteland).
     - Sequence of 6-byte records `(BE16 kind_tile, signed BE16 dest_x, signed BE16 dest_y)` terminated by
       `kind_tile & 0xFF00 == 0xFF00` (up to 400 entries). Negative `dest_x`/`dest_y` are clipped at `0`.
     - High byte `kind = kind_tile & 0xFF00`, low byte `tile_index = kind_tile & 0x00FF`:
       - `0xFF00`: End of script.
       - `0xFE00`: No-op / skip slot.
       - `0x0300`: Blit a `32 × 25` 5-plane cookie-cut tile from the region's **foreground/object
         sheet** (`test[0]` for regions 0/1, `test[2]` for region 2, `test[3]` for region 3), with
         no tile index offset.
       - Any other high byte (`0x0000`, `0x0100`, `0x0200`, `0x0400`): Blit a `32 × 25` 5-plane
         cookie-cut tile from the **shared main tile sheet** (`test[1]`).
     - **Tile Source Coordinates:** Within a 320 × 200 tile sheet (10 columns of 32 px × 8 rows of
       25 px = 80 tiles), `tile_index` (`0..79`) maps to
       `src_x = (tile_index % 10) * 32`, `src_y = (tile_index // 10) * 25`.
     - **Foreground Plane Restore:** After arena composition finishes, rows `24..199` (`7,000`
       bytes) of plane 3 (`bitplane[3]`) are saved as a foreground mask so objects behind
       foreground scenery elements can be masked during combat.

---

## 5. Amiga Hunk Executables (`program` and `mog`)

Per ADR-001, original animation scripts, AI tables, palette tables, and synth tables are **never**
pasted into Python source code; they are parsed at runtime from the user's own `program` and `mog`
AmigaDOS Hunk executables on Disk A.

### 5.1 AmigaDOS Hunk Format
- `+0x00`: `BE32` magic = `0x000003F3` (`HUNK_HEADER`).
- `+0x04`: `BE32` resident library string list (`0`).
- `+0x08`: `BE32` `table_size` (number of hunks).
- `+0x0C`: `BE32` `first_hunk` (`0`).
- `+0x10`: `BE32` `last_hunk` (`table_size - 1`).
- `+0x14`: `table_size` `BE32` words giving the allocation size in 32-bit longwords of each hunk
  (bits 30–31 hold `MEMF_CHIP` / `MEMF_FAST` flags; mask with `0x3FFFFFFF` and multiply by 4 for
  allocated byte size).
- **Hunk Blocks (`0 .. table_size - 1`):**
  - `HUNK_CODE` (`0x3E9`) or `HUNK_DATA` (`0x3EA`): followed by `BE32 data_longs` and
    `data_longs * 4` raw big-endian bytes (zero-padded to the header allocation size).
  - `HUNK_BSS` (`0x3EB`): followed by `BE32 alloc_longs` (zero-filled in memory).
  - `HUNK_RELOC32` (`0x3EC`): repeating groups of `(BE32 count, BE32 target_hunk, BE32 offsets[count])`
    until `count == 0`. Each offset in the current hunk has the runtime base address of `target_hunk`
    added to its `BE32` value.
  - `HUNK_END` (`0x3F2`): closes the current hunk.

### 5.2 Key Hunk Sections in `program` (`60,472` B, 34 hunks) & `mog` (`172,260` B, 46 hunks)
- **`program` (Overworld & Intro):**
  - `S_2`: Text strings and intro/ending animation script data.
  - `S_3`: Overworld/intro globals and scene tables.
  - `S_11`: 10 animation job slots (30 bytes/job).
  - `S_28`: Built-in 1,024-byte 8×8 bold font (`128 × 8` bytes, overwritten by `bold.f`).
  - `S_32` / `S_33`: Palette constants and VBL fade/cycle state.
- **`mog` (Main Loop, Map, & Combat):**
  - `S_4`: Master data hunk: menu descriptors, knight name buffers, creature type definitions,
    encounter bands, directional combat action tables (facing right and facing left), knight and
    creature combat bytecode scripts, and damage/defense tables.
  - `S_33`: Built-in 1,024-byte 8×8 bold font.
  - `S_44`: Synth sound-effect sequence pointer table (`168` `BE32` offsets) and bytecode streams.
  - `S_45` (`MEMF_CHIP`): `168` bytes of single-cycle hardware waveforms (`+0..+167`), followed at
    `+168` by `131` × 14-byte synth instrument records (`9` internal waveform instruments + `122`
    external `.a` bank sample instruments) and a 14-byte terminator.

---

## 6. Audio Formats: `.a` Sample Banks, Synth Sequencer, & `.cmp` Music

### 6.1 `.a` Sound Sample Banks (`13` files across Disks B & C)
- **Files:**
  - Disk B: `he.a` (ritual/screen bank), `kn.a` (knight combat bank), `Ra.a` (Ratmen),
    `re.a` (campaign music), `to.a` (Troll), `tr.a` (all Trogg variants), `wn.a` (unused loader).
  - Disk C: `ba.a` (Balok), `be.a` (Beast), `dr.a` (Dragon), `Gu.a` (Guardian), `mu.a` (Mudmen),
    `wz.a` (Wizard).
- **Container:** 12 of the 13 `.a` banks are wrapped in a 32-byte single-section Amiga Hunk header
  (`HUNK_HEADER` + 1 `HUNK_CODE` section + 4-byte `HUNK_END` footer); `wn.a` is a direct IFF
  `FORM....8SVX` container.
- **Decompressed Payload:** Raw concatenated **8-bit signed PCM** (`int8`, `-128..+127`) waveforms
  (often containing embedded IFF `FORM....8SVX` headers) for the Amiga Paula DACs.
- **Instrument Addressing (`mog` Hunk `S_45` at `+168`, `131` records × `14` bytes):**
  - Each 14-byte `SynthInst` record has:
    - `+0`: `BE16` `loop_flag` (`int16`: `< 0` means looping, `>= 0` means one-shot; §6.2.2).
    - `+2`: `BE16` `loop_offset` (byte offset from sample start for loop point).
    - `+4`: `BE16` `length_words` (sample length in 16-bit words; byte length = `length_words * 2`).
    - `+6`: `BE32` `sample_offset` (for instruments `0..8`, relocated offset in `S_45` `0..167`;
      for instruments `9..130`, byte offset inside one of the 5 runtime bank slots).
    - `+10`: `BE32` `pitch_offset` (relocated hunk-44 offset of the instrument's period table;
      a note reads the word at byte offset `2 * (4 * note + transpose)`, §6.2.6).
  - **Paula Sampling Frequency:** Given a Paula period word `P` (typically `124..856`), the PAL
    sample rate is $f_s = \lfloor 3,546,895 / P \rfloor\text{ Hz}$ (for standard C-2 period `214`,
    $f_s \approx 16,574\text{ Hz}$; for period `428`, $f_s \approx 8,287\text{ Hz}$).

### 6.2 Sound front end and 4-voice synth sequencer (`mog` hunks 16, 44, 45)

Every `mog` sound, music and effects alike, is a *sequence* started on one of Paula's four
channels. A sequence is a byte stream that the synth in hunk 44 interprets once per PAL VBL. The
hunk-16 front end decides which channel a sound effect gets. Nothing in this subsection feeds
back into the simulation: `sim` only reports requests (§10.32), and `app` plays them. The
behaviour below is implemented in `app/synth.py` and `app/paula.py`; tables, cell values and
operands come from the user's `mog` (`assets/synth_data.py`).

**Supported version.** The decoder validates the `mog` hunk-0 CRC along with checksums of the
hunk-44 synth header/code region and the hunk-16 sound front-end region before decoding table
pointers and relocation entries into the expected hunks.

#### 6.2.1 Front end (hunk 16)

Two session-persistent state cells govern channel allocation: the *busy byte* (initially `0`, one
bit per channel `0..3`) and the *cursor* word (initially `0`, remembering the channel used last).

- *Fixed* start (channel `n` in `0..3`): set bit `n` of the busy byte and start the sequence on
  channel `n`. Area music uses these to reserve its channels from sound effects.
- *Release* (channel `n`): mask the busy byte to clear bit `n` and bits `4..7`, then *play* the
  silence sequence (`0xA7`). The silence lands on the next free channel in cursor order, which
  need not be channel `n`.
- *Play*: if all four low busy bits are set, nothing happens. Otherwise advance the cursor
  (`(cursor + 1) & 3`) until it names a channel whose busy bit is clear, and start the sequence
  there. The channel is not marked busy, so effects rotate across unreserved channels and can
  replace one another.
- *Stop all*: clear the busy state, then issue all four channel releases in order so silence
  covers every channel.
- *Init tail*: clear the busy state while keeping the cursor.

A *direct* start (§12.31, `SoundKind.START`) invokes the synth start directly without touching the
busy byte. Release requests carry their own channel mask and silence sequence id, decoded at
runtime (§10.32).

#### 6.2.2 Data (hunks 44 and 45)

The synth data decoded from the user's `mog` hunks 44 and 45 consists of:

| Item | Location | Meaning |
|---|---|---|
| Sequence table | Hunk 44 | 168 big-endian 32-bit offsets relocated into hunk 44. Entry `0` is null (idle voice). Sequence `0xA7` is silence. |
| Instrument table | Hunk 45 (`+168`) | 131 rows of 14 bytes: loop word (signed), loop offset in bytes, length in words, sample address/offset (long), pitch table offset (hunk-44 long). |
| Vibrato rows | Hunk 44 | 15 signed bytes per row (rows `0..6` used by sequences). |
| Envelope rows | Hunk 44 | 8 bytes per row. |
| Tempo cell | Hunk 44 | 16-bit tempo word, initially `0` on `mog` reload. |
| Tempo dividend | Hunk 44 | Constant dividend (`750`): command `0x94` stores `750 // argument`. |
| Fade cell & attenuation | Hunk 44 | Fade flag word and per-voice attenuation step (`16`). |
| Rest and park buffers | Hunk 45 | One-word silence/park buffers at the start of the instrument table and waveform 0. |
| Start period | Hunk 44 | Initial period (`0x100`) assigned to a freshly started voice. |
| Init wipe | Hunk 44 | Zeroes the four 128-byte voice stacks, the lock word, and the adjacent pitch-table lead word on initialization. |

The first nine instruments are single-cycle waveforms stored at the start of hunk 45. The other
122 instruments hold byte offsets inside one of the five sound-bank slots (§6.2.10). An unloaded
bank slot reads silence.

**Instrument loop word.** Negative means *looping*: after the first pass, the channel replays
the part from the loop offset to the end. With loop offset `0`, the whole sample repeats and no
interrupt is needed. Non-negative means a one-shot sample. The nine waveforms loop whole; most
bank samples are one-shots, while ten loop (seven starting at a non-zero offset).

#### 6.2.3 Voice state

Each channel has a 148-byte voice record (initially zero in the file). Its fields are:

- the channel's DMA and interrupt words, and an interrupt countdown;
- the pitch table, the envelope (`0` = none) and the stack pointer;
- the instrument's sample address, loop word, loop offset and length;
- the last note, the volume and a retrigger flag;
- the envelope timer, on flag and phase;
- the sequence start and position (`0` = idle), the ticks left of the current note and the note
  length;
- the base volume, and the base and output period;
- two tremolo delay/step counter pairs, three vibrato pairs and the loaded 15-word vibrato row;
- the tremolo and vibrato offsets, the repeat flags (bit 0 tremolo, bit 1 vibrato), the
  transpose and the fade attenuation.

#### 6.2.4 Init

Init runs once per entry into `mog`:

- Paula is reset: the four channels' audio DMA, interrupts and requests are cleared, and every
  channel is parked on the park buffer at volume `0`.
- Each voice's interrupt countdown becomes `2`, its sample becomes the park buffer with length
  `8` words, and its stack pointer becomes the stack top.
- The init wipe zeroes the four voice stacks and the adjacent lead word.

Because each entry into `mog` reloads its hunks fresh, voice records, stacks, tempo, and front-end
cells all start from their initial file values (`Synth.init` and `SoundFront.load`). The synth
operates on a working copy of hunk 44.

#### 6.2.5 Start a sequence on a channel

1. Clear the voice's active runtime fields while preserving the interrupt countdown; reset
   transpose and fade attenuation, and reset the stack pointer to the stack top.
2. Disable the channel's interrupt, clear its request, stop its DMA, and set volume `0`, the park
   buffer, length `1`, and period `1`. Then enable its DMA again.
3. Set sequence start and position to the table entry for the requested sequence.
4. Load instrument `0`. Set base and output period to the start period.
5. Write the instrument's sample, length, and start period to the channel.
6. Stop DMA only on the channel being started (`channel_dma(channel)`), leaving other active
   channels undisturbed.

#### 6.2.6 Tick

Each PAL VBL runs three passes across voices `0..3` in order:

1. **Voice step** for voices `0..3`.
2. **Envelope step** for voices `0..3`.
3. **Register pass** for voices `0..3`.

**Voice step.** An idle voice (position `0`) is skipped completely. If the note has ticks left,
go straight to modulation. Otherwise, if the loop offset is `0`, put the channel at rest: stop its
DMA and interrupt, clear its request, then set volume `0`, the rest buffer, length `1`, and period
`1`, and restart DMA. Then read the stream:

- A byte below `0x80` is a **note**. Store it, and put the channel at rest as above, but without
  restarting DMA. With an envelope, set the envelope's on flag (high byte) and clear its phase,
  the volume, and the timer. The base period is the pitch-table word at byte offset
  `2 * (4 * note + transpose)` (16-bit signed index). Set the retrigger flag. Reload the tremolo
  counters and clear the tremolo offset, then do the same for the vibrato. A note ends the read.
- A byte of `0x80` or more is a **command**. Valid commands are the multiples of 4 from `0x80` to
  `0xD4`; any other value raises a decode error.

| Byte | Effect |
|---|---|
| `0x80 v` | base volume = `v` |
| `0x84 x`, `0xA0 x`, `0xA4 x` | skip one byte |
| `0x88` | position = sequence start; continue reading |
| `0x8C n` | note length = `(n * tempo) & 0xFFFF` |
| `0x90` | end the read |
| `0x94 d` | tempo = `750 // d` (unsigned; `d == 0` raises an error) |
| `0x98 c b...` | note length = `(sum of next c bytes) * tempo` (`c == 0` reads `65,536` bytes) |
| `0x9C r` | clear repeat bits 0 and 1, load vibrato row `r` (15 sign-extended bytes), and clear both tremolo delays, all three vibrato delays, and both offsets (step counters unchanged) |
| `0xA8 f` | repeat flags `|= f` |
| `0xAC` | stop: ticks left = 0, position and sequence start = 0, disable interrupt, clear request, stop DMA, clear retrigger flag, end the read |
| `0xB0 s` | push position (32-bit), then jump to sequence `s` |
| `0xB4` | pop position |
| `0xB8 t` | `transpose += signed(t)`; `t == 0` resets `transpose = 0` |
| `0xBC t` | `transpose = signed(t)` |
| `0xC0 n` | loop start: push position and `n`; `n == 0` pushes a null loop |
| `0xC4` | loop end: pop a null loop; otherwise jump back and decrement counter so the body runs `n + 1` times |
| `0xC8 e` | envelope = row `e` |
| `0xCC` | no envelope |
| `0xD0 i` | load instrument `i` (loop word, loop offset, length, sample address, pitch table) |
| `0xD4 s` | jump to sequence `s` (no return) |

When the read ends, store the position and set ticks left = note length. A stop also takes this
path, so its modulation and register writes still happen this tick.

*Modulation.* Decrement ticks left by one (16-bit wrap). Without an envelope, run the tremolo. For
stage 0, then stage 1:

- a non-zero delay is decremented, ending the stage search;
- otherwise a non-zero step count is decremented, the stage's delta is added to the tremolo offset,
  and the delay is reloaded, also ending the stage search.

If no stage acted, clear the tremolo offset and, with repeat bit 0, reload the tremolo counters.
The vibrato works the same way with stages 0 to 2 and repeat bit 1, except that it keeps its
offset when no stage acts. Finally, without an envelope, `volume = (base_volume + tremolo_offset) & 0x3F`.
In every case, `output_period = base_period + vibrato_offset`.

Row layout (word index): `0..1` tremolo steps, `2..4` vibrato steps, `5..6` tremolo deltas,
`7..9` vibrato deltas, `10..11` tremolo delays, `12..14` vibrato delays. Reloading copies the
steps and delays from the row into the counters.

**Envelope step.** Skipped for an idle voice and for a voice without an envelope. A running
timer is counted down, and the step waits until it reaches `0`. With envelope bytes `e0..e7`:

- *Release* (on flag clear): clear the phase. If the volume is non-zero, `timer = e7`, and the low
  byte of the volume drops by `e6`, clamping at `0`.
- *Attack* (phase 0): `timer = e1`; add `e0` to the volume's low byte. At or above the base volume
  (unsigned word compare), clamp to it and go to phase `1`.
- *Decay* (phase 1): `timer = e3`; subtract `e2` from the low byte, clamping values `>= 0x40` to `0`.
  If at or above `e4`, store it; otherwise advance phase and fall through into sustain.
- *Sustain*: `volume = e4`. Once the low byte of ticks left is `<= e5` (signed byte compare),
  clear the on flag.

**Register pass.** Write the output period, then `max(0, volume - fade_attenuation)`.
If the retrigger flag is set:

1. Clear it, write the sample address and the length, and set the interrupt countdown to `2`.
2. Start DMA and clear the channel's request.
3. A one-shot instrument enables the channel's interrupt. A looping instrument with loop offset `0`
   disables it, because it needs no reload. A looping instrument with a non-zero loop offset sets
   the countdown to `1` and enables it.

#### 6.2.7 Audio interrupt

While any audio request is pending (checked in channel order `0..3`), acknowledge it. If that
channel's interrupt is enabled, service it:

- Decrement the interrupt countdown.
- Looping instrument: point the channel at the loop region (`sample + loop_offset`,
  `length - loop_offset // 2`) and disable the interrupt.
- One-shot with countdown `0`: disable the interrupt and stop DMA.
- Any other one-shot: point the channel at the park buffer, length `1`.
- Clear the request again.

A one-shot therefore takes two interrupts: one when the sample begins (queue the park buffer next)
and one when the park buffer begins (switch DMA off).

#### 6.2.8 Fade

This hook runs on every step of a palette fade. When the fade flag is set, every voice's
attenuation becomes `16`; otherwise it becomes `0`. A silent fade-out sets the fade flag for the
36 frames of the fade, clears it, and then calls *stop all*. Attenuation remains until the next
fade step or until that voice starts a new sequence (including the silence starts issued by
*stop all*).

#### 6.2.9 Paula model (`app/paula.py`)

This part is not original code. It turns register writes into sound:

- Registers per channel: location, length (0 = 65,536 words), period and volume. A period of 0
  means 65,536; below 124 the DMA rate limits it to 124. The volume uses its low 7 bits, and
  64 or more plays as 64. The location ignores bit 0.
- DMA rising edge: at the end of the CPU batch that caused it (the tick, one start, or one
  interrupt), the channel latches location and length, raises its request and starts playing the
  first byte. Off then on within one batch is a restart; on then off is nothing.
- When the latched buffer runs out, the channel latches the *current* location and length
  registers, raises its request, and continues. A raised request whose interrupt is enabled calls
  the synth's interrupt routine at that moment.
- Writing location or length while a buffer plays only changes the next buffer. Period and
  volume apply from the moment of the write, and the playing position is kept.
- The four channels mix as Amiga stereo: 0 and 3 left, 1 and 2 right. Each output sample is the
  channel's current byte × volume, sampled at the output rate without filtering.
- Address space: the waveform hunk and each of the five bank buffers are separate regions. Any
  address outside a loaded region reads silence.
- Each host VBL runs the synth tick, then that tick's start requests, then renders one fiftieth
  of a second. The original makes its starts during the frame after the VBL, so only sub-frame
  timing differs. ADKCON is not modelled: init writes it to clear modulation, which the synth
  never enables.
- Host output (not original): the host loop runs VBLs in bursts that follow the display (0, 1
  or 2 per 60 Hz frame), so each rendered fiftieth goes into a PCM ring. An SDL audio callback
  drains it at exactly the render rate (no device-side rate change). Playback starts once one
  device chunk plus two VBLs are queued, and starts again the same way after any underrun.
  Above six further VBLs the oldest frames are dropped to the middle of that window, which
  bounds latency when the host clock drifts ahead (`app/audio_stream.py`, ADR-007). Queueing
  one `pygame.mixer` sound per VBL is wrong: a channel holds a single queued sound, so bursts
  overwrite chunks and gaps starve the channel, causing audio jitter.

### 6.2.10 Bank loading and instrument relocation

`mog` hunk 16 defines the campaign bank loader and individual per-creature/per-screen bank loaders.
Each loader identifies its `.a` filename, one of five destination bank slots (knight, shared
creature/screen, campaign, wizard, Ratmen), and requested byte count. Reading a bank skips the
32-byte Amiga hunk wrapper before copying the raw memory image, preserving any embedded IFF headers
so sample byte offsets remain exact. Short reads leave trailing bytes untouched (zero in a fresh
slot), and loading a new bank into a slot replaces only that slot's bytes without rewriting
instrument offsets or resetting voices.

The bank-relocation table in `mog` maps each external instrument (`9..130`) in hunk 45 to an
immutable `(bank_slot, byte_offset)` pair resolved dynamically against active sample memory;
internal waveform instruments (`0..8`) keep their hunk-45 offsets. Repeat bank loads never
accumulate base addresses, and unloaded slots read silence. The startup campaign bank is loaded on
entry to `mog`; knight and creature banks are loaded by their fight loaders, and wizard/ritual
callers install their decoded banks before starting their first sequences.

### 6.3 `.cmp` Music Modules (`music.cmp`, `vmusic.cmp` on Disk A)
- Both RNC1-compressed modules use the four-channel, 31-sample MOD layout.
  - Decompress with the RNC1 backward decoder (§2.2).
  - Standard 1,084-byte ProTracker header:
    - `+0..+19`: 20-byte module title.
    - `+20..+949`: 31 × 30-byte sample headers (`+22`: `BE16` length in words, `+24`: `uint8`
      finetune, `+25`: `uint8` volume `0..64`, `+26`: `BE16` repeat start in words, `+28`: `BE16`
      repeat length in words).
    - `+950`: `uint8` song length in pattern positions (`1..128`).
    - `+952..+1079`: 128-byte pattern order table (`max_pattern = max(order_table) + 1`).
    - `+1080..+1083` holds the four ASCII signature bytes. Both original modules contain `FLT4`.
      The synthetic test module contains `M.K.`.
    - `+1084 .. +1084 + max_pattern * 1024`: Pattern data (`64` rows × `4` channels × `4` bytes).
    - Followed by raw 8-bit signed PCM sample data for all 31 samples.

#### 6.3.1 Original program player

`assets/music_data.py` validates `program`'s player hunk checksum and decodes the 37-word period
table, 32-byte vibrato sine table, and initial speed (`6`). Finetune is ignored. Each PAL tick
increments the tick counter; when it reaches `speed`, the counter resets and the next pattern row
is read; otherwise per-tick effects are applied across all four channels. Because initial speed is
`6`, the first row starts on VBL 6. There is no CIA tempo change.

Initialization computes the sample-data base from `max(order_table)` across all 128 order bytes
and zeroes the first four bytes of each sample (including zero-length slots). Each voice retains
its current sample, period, volume, portamento target/direction/speed, and vibrato parameter/phase
across rows and module stop. Stopping a module detaches the tick job without halting Paula DMA;
entering `mog` resets Paula.

A non-zero sample number loads its sample start, length, repeat start/length, and header volume. A
non-zero repeat start sets the initial play length to `repeat_start + repeat_length`. A non-zero
note restarts DMA unless effect `3` (tone portamento) is active, which instead sets the slide
target and direction. New notes start together across all four channels, followed by writing loop
registers in reverse channel order. Sample memory is signed 8-bit PCM rendered through the
event-level Paula model (§6.2.9) without synth interrupts.

Between row ticks:
- Effect `0` (arpeggio): cycles root, high-nibble, and low-nibble semitone offsets at `tick % 3`
  using the decoded period table.
- Effect `1` (portamento up): subtracts the current row parameter from `voice.period` and clamps
  cleanly to `113..856` (no parameter memory, no underflow wraparound).
- Effect `2` (portamento down): adds the current row parameter to `voice.period` and clamps cleanly
  to `113..856` (no parameter memory).
- Effect `3` (tone portamento): remembers a non-zero speed and slides `voice.period` toward its
  target, clamping and clearing the target on arrival.
- Effect `4` (vibrato): remembers a non-zero parameter, indexes the vibrato table at
  `(phase >> 2) & 31` with amplitude `(wave * (parameter & 15)) >> 6`, adds or subtracts according
  to phase sign, and advances `phase` by `(parameter >> 2) & 60`.
- Every other effect restores the base period.
- Effect `A` (volume slide): adds the high nibble if non-zero, otherwise subtracts the low nibble,
  clamped to `0..64`.

On a pattern row:
- Effect `B` (position jump): sets song position to `parameter - 1` and toggles the break flag.
- Effect `D` (pattern break): toggles the break flag and ignores its parameter, always advancing to
  row `0`.
- Effect `C` (set volume): writes the immediate volume (clamped against `64`) without modifying the
  stored sample volume.
- Effect `F` (set speed): uses the low 5 bits as speed, ignores `0`, and resets the tick counter
  when accepted.
- Other commands (including `E` and `9`) are no-ops. Each row advances by 16 bytes; reaching 1,024
  wraps to row `0`, clears the break flag, and advances the order position. A pending break flag
  likewise advances order position and resets row `0`. Song positions wrap at `128` and at song
  length.

#### 6.3.2 Mog scene sounds

Map music consists of four direct synth starts decoded from `mog` (direct starts do not reserve
busy bits). Service, wizard, dice, loading, and ritual tables likewise decode their channel-specific
starts from `mog`.

UI and outcome cues decoded from `mog`:
- Sheet click: single `PLAY` sequence shared across rest, offer, and take interactions.
- Good jingle: four ordered `PLAY` requests followed by an 8-VBL wait.
- Bad jingle: two ordered `PLAY` requests followed by an 8-VBL wait.
- Sheet `buy`, `sell`, and `coin` events print status text only and emit no sound requests.

Silent fade sets the synth fade flag, starts a period-2 black palette fade, waits 36 VBLs, clears
the fade flag, and calls *stop all*. Only its explicit callers use audio attenuation: farewell,
fight close, shared return from places, ritual-message close and ritual completion, wizard
farewell, dice leave, service leave, and fight-loading close. Regular fade-out and fade-in
transitions run the palette fade hook with the fade flag clear and do not stop audio. The host
retains the active caller while a silent fade runs (even on an already-black palette), and new
starts wait until that fade finishes. Next Day restarts the four map music sequences.

---

## 7. 50 Hz PAL Timing, Bytecode VMs, & Simulation Records

### 7.1 50 Hz Hardware Tick & Frame Divisors
- The master simulation clock is the **50 Hz PAL Vertical Blank Interrupt (VBL)** (`20 ms` per tick).
- Every VBL increments the monotonic frame counter and decrements any active frame-wait countdown:
  1. Advances palette fade/cycle/ramp state machines (`render/palette_fx.py`).
  2. Advances audio (ProTracker module playback in `program` scenes; 4-voice synth in `mog` scenes).
  3. Runs the active frame/animation tick when not throttled.
- **Combat Frame Rate Divisor:**
  - Normal combat speed: `6` VBLs per combat step ($50 / 6 \approx 8.33\text{ Hz}$, `120 ms` per
    combat frame).
  - Fast combat mode: `5` VBLs per combat step ($50 / 5 = 10.0\text{ Hz}$, `100 ms` per combat
    frame).

### 7.2 Animation & Combat Bytecode Virtual Machines
Both `program` (intro/ending scenes) and `mog` (combat scenes) execute bytecode scripts from their
DATA hunks on up to **10 concurrent job slots** (sorted each tick by ascending ground `depth` for
painter's order).

- **Draw Instruction (`opcode 0x00..0x7F`, 6 bytes):**
  - `+0`: `uint8` `op` — `cel_slot = (op & 0x1F) >> 2` (encoded as `slot * 4`: `0x00, 0x04, 0x08, 0x0C, 0x10` for the 5 cel-table slots in the active frame list).
  - `+1`: `uint8` `frame_index` (`0..frame_count-1`).
  - `+2`: `int8` `dy` (signed vertical offset added to `job.depth + job.height`).
  - `+3`: `uint8` `draw_flags`:
    - Bit 0 (`0x01`): Register cel in the job's isolated **Hurt List** (`job.hurt`).
    - Bit 1 (`0x02`): Register cel in the job's isolated **Attack List** (`job.attack`).
    - Bit 4 (`0x10`): Stamp directly into the static background buffer instead of the per-frame
      transient sprite pass (used for blood splats and fallen corpses).
    - Bit 5 (`0x20`): Set the text-overlay display flag.
    - Bit 6 (`0x40`): Exclude this cel from expanding the actor's union body bounding box.
    - Bit 7 (`0x80`): Skip this draw (and its hit/hurt registration) when Gore is off / demo mode is active.
  - `+4`: `BE16` `dx` (`int16` signed horizontal offset). Top-left screen $X$ is `job.x + dx` when facing right (`!(job.flags & 2)`), or `job.x - dx - frame_width` when mirrored/facing left (`job.flags & 2`).
  - Multiple draw instructions execute sequentially within the same tick until a 2-byte `0xFF` frame-boundary marker is reached.

- **2-Byte Frame Boundary Markers (`0xFF <next>`):**
  - `0xFF 0x00` (and any `next` other than `0xFF`/`0xFE`): End current frame, advance `job.pc += 2`, and yield until the next tick.
  - `0xFF 0xFF`: End current frame AND terminate the script (`job.running = 0`), unless `loop2` is active and has remaining iterations (in which case `job.pc = work.loop2_pc`).
  - `0xFF 0xFE`: End current frame AND step `loop2` (decrement `work.loop2_count`; if non-zero jump to `work.loop2_pc`, else clear `work.loop2_active` and advance `job.pc += 2`).
  - Before checking `next`, end-of-frame evaluates active `loop1` (`work.loop1_active`), active motion block (`work.motion_active`), and armed deferred jump (`work.call_armed`) in that priority order.

- **Control Opcodes (`mog` `S_4` fight-script bytecode):**
  - `0x80 <facing:u8>` (2 bytes): Set `job.flags = facing` (1 = right, 3 = left), or toggle bit 1 (`job.flags ^= 2`) when `facing == 0xFF`. Also updates the owner actor's facing field.
  - `0x84 <mode:u8> <target:BE32>` (6 bytes): If `mode == 3`, jump immediately (`job.pc = target`); otherwise arm deferred continuation (`work.call_pc = target`, `work.call_armed = 1`, `job.pc += 6`) taken at the next `0xFF` marker.
  - `0x88 <count:u8>` (2 bytes): Begin `loop1` (`work.loop1_active = 1`, `work.loop1_pc = pc + 2`). If `count == 0`, pick a random count in `1..31` from the simulation PRNG.
  - `0x8C <param:u8> <count:u8> <flags:u8> <vy:u8> <vy_lim:u8> <vx:u8> <vx_lim:u8>` (8 bytes): Arm 16-bit integer motion block (`work.motion_active = 1`, `work.return_pc = pc + 8`). Stepped at each `0xFF` marker for `count` steps: `flags` bit 0 rises (`height -= vy`), bit 1 falls (`height += vy`, clamped to `0`), bit 4 moves in facing direction, bit 2 moves opposite, bit 5/7 lock `vy`/`vx` acceleration, bit 6 keeps current script instead of returning to `work.return_pc`.
  - `0x94 <count:u8>` (2 bytes): Begin `loop2` (`work.loop2_count = count`, `work.loop2_active = 1`, `work.loop2_pc = pc + 2`).
  - `0x98 <pad:u8> <target:BE32>` (6 bytes): Jump to `target` if Gore-off / demo flag is non-zero; else `pc += 6`.
  - `0xA0 <flags:u8> <dx:BE16> <dy:BE16> <dz:BE16>` (8 bytes): Move job position. If `flags & 0x40`, set absolute `(x, height, depth) = (dx, dy, dz)`. Otherwise add/subtract `dx` (respecting left facing `job.flags == 3` and `flags & 1`), `dy` (`flags & 8` subtracts), and `dz` (`flags & 0x20` subtracts).
  - `0xA4 <sound_id:u8>` (2 bytes): Trigger synth sound sequence `sound_id`.
  - `0xA8 <size_flags:u8> <offset:s16> <value:BE32>` (8 bytes): Write low byte (`size_flags & 1`), word (`size_flags & 2`), or long (`else`) to the owner actor via `ScriptFieldAdapter` at signed byte offset `offset`.
  - `0xAC <armed:u8> <target:BE32>` (6 bytes): Arm (`armed != 0`) or disarm secondary pass script (`work.spawn_pc = target`, `work.spawn_armed`), executed on a scratch copy of the job (`height = 0`) before the main pass.
  - `0xB0 <pad:u8> <routine_id:BE32>` (6 bytes): Invoke engine callback routine (e.g. creature death handler).
  - `0xB4 <pad:u8> <target:BE32>` (6 bytes): If owner `hp <= 0`, jump to `target` and reset `Work` (preserving `spawn_armed`/`spawn_pc`); else `pc += 6`.
  - `0xB8 <pad:u8> <target:BE32>` (6 bytes): Spawn child object job running script `target`.
  - `0xBC <pad:u8>` (2 bytes): Kill job and deactivate owner (`job.active = 0`, `job.running = 0`).
  - `0xC0 <set_id:u8>` (2 bytes): Select active frame-table list `set_id - 1` (`1` = knights `KN1..KN4`, `2` = creature `0..4`, `3` = map, `4` = effects).
  - `0xC4 <pad:u8> <target:BE32>` (6 bytes): Jump to `target` if current knight's job has the same `flags` facing; else `pc += 6`.
  - `0xC8 <size_flags:u8> <offset:s16> <target:BE32>` (8 bytes): Jump to `target` if owner field at `offset` is zero.
  - `0xCC <size_flags:u8> <offset:s16> <target:BE32>` (8 bytes): Jump to `target` if owner field at `offset` is non-zero.
  - `0xD0 <pad:u8>` (2 bytes): Reset `Work` scratch block (preserving `spawn_armed` and `spawn_pc`).
  - `0xFD` (1 byte): Jump immediately to `work.return_pc` (`0x8C` continuation).
  - `0xFE` (1 byte): Jump immediately to `work.loop2_pc` (`0x94` loop start).

- **Script Pointer Tables (`mog` `S_0` / `S_1` / `S_4`):**
  - The two directional action tables in `S_4` are 11-entry `BE16` tables mapping joystick direction codes to byte offsets `(0, 4, 8, ..., 32)` into the action-script pointer table — they are **not** bytecode PCs.
  - At startup and arena initialization, `mog` populates 9-entry `BE32` pointer tables (action scripts, hurt scripts, damage values, defense values) and 24-entry walk-script tables (3 directional blocks of 4 phases plus terminator/padding) with `HUNK_RELOC32`-relocated `S_4` bytecode offsets, and assigns per-actor idle and fallback script pointers to each `Actor` record.

### 7.3 Core Simulation Struct Layouts (`mog`)
Superseded by §9, which holds the verified actor, inventory, lair, map-node, and job layouts.

### 7.4 Starting Cinematic & `program` Scene Engine (`S_2` / `intro.stile`)
The `program` executable drives the starting cinematic and ending cinematic using data tables in
Hunk 2 (`S_2`, `12,288` bytes) and the `.stile` vertical scroll map:

- **Vertical Panorama Tilemap (`intro.stile`, `960` bytes = `480` `BE16` words):**
  - Defines a `10 × 48` grid of `32 × 25` pixel blocks (`320 × 1200` pixels total) assembled from
    three `320 × 200` `.piv` tile-atlas images (`[bg1a.piv, bg1c.piv, bg1b.piv]`, each holding
    $10 \times 8 = 80$ blocks).
  - For each word `code`: `picture_index = code // 80` (`0..2`), `tile_index = code % 80`,
    `src_row = tile_index // 10`, `src_col = tile_index % 10`.
  - `progress` (`0..1000`) is the vertical scroll offset $Y \in [0, 1000]$ into the `320 × 1200`
    panorama: `progress = 0` shows the full moon in the starry sky (`y = 0..199`), scrolling down
    through the treetop canopy (`bg1c.piv` blocks) to `progress = 1000` (`bg1b.piv` forest floor,
    `y = 1000..1199`).
- **Calligraphy Font (`bold.f`) & `S_2` Text Records:**
  - Character lookup table in `S_2` (`104` bytes, decoded at runtime from `program` via §12.42)
    maps `ord(ch) - 0x20` to a glyph frame index in `bold.f`. Frame `0x49` (`73`, `305 × 54`) is
    the title banner blitted at top-left `(9, 60)`.
  - Each glyph advances $X$ by `frame.width - 2` (`advance_bias = -2`).
  - Text linked-list nodes in `S_2` (`14` bytes, `>IHHHI`):
    `(string_offset, x, y, style, next_node_offset)`. When `style & 1`, the line is horizontally
    centered on `320` px (`x = ((320 - line_width) & 0xFFFF) >> 1`).
  - Six credit pages on the `progress = 0` moon screen (linked text lists decoded at runtime from
    `program` via §12.42) animate a five-entry warm highlight palette ramp across indices
    `(5, 9, 10, 11, 12)` decoded from `program` while keeping the moon backdrop visible.
- **`program` `S_2` Animation Bytecode:**
  - Uses 5 cel slots (`[au1.cel, li1.cel, ha1.cel, dw1.cel, da1.cel]`).
  - Right-facing scene jobs spawn at `(x=160, height=0, depth=100, flags=1)` (unmirrored);
    left-facing scene jobs spawn at `(x=120, height=0, depth=100, flags=3)` (horizontally mirrored,
    `flags & 2`).
  - Draw opcodes `0x00..0x1F` (`6` bytes `[op, frame, dy_s8, d3, dx_be16]`):
    `slot = (op & 0x1F) >> 2`. Top-left screen position is `sx = x - dx - width` when mirrored
    (`flags & 2`), else `sx = x + dx`; `sy = height + depth + dy`. When `d3 & 0x10`, the cel is
    also stamped permanently into the scene's `shown` background buffer. Multiple draw opcodes
    execute within a single frame until the 2-byte `0xFF <next>` marker (`0xFF 0x00` = end of
    frame, `0xFF 0xFF` = end of script).
  - Control opcodes: `0x80 <u8>` sets/toggles `flags`; `0x84 <u8 mode> <BE32 target>` jumps (`mode=3`)
    or defers jump until end of frame; `0x88 <u8 count>` starts a frame loop; `0xB4 0x00 <BE32 fn>`
    triggers lightning palette flashes decoded from `program` `S_0`.
  - Foreground occlusion cel `ov1.cel`: frames `0` (`0, 56`) and `3` (`51, 134`) (plus `1` at
    `157, 104` and `2` at `297, 82` in phase 1) are blitted over the playfield after job draws.
- **Story Sequence Order:**
  1. Publisher logo (`mindscape` screen).
  2. Moon backdrop (`intro.stile` at `progress = 0`) with `bold.f[0x49]` title logo and 6 credit pages.
  3. `intro.stile` vertical camera pan from `progress = 0` (moon) to `1000` (`bg1b.piv` forest floor).
  4. Scene `001B` (`bg1b.piv`, speed `8`): 5 staggered druids carrying torches (`12` frames apart).
  5. Scene `001C` (`bg2.piv` + `ov1.cel` phase 1, speed `8`): 5 staggered druids approaching Stonehenge (`8` frames apart).
  6. Scene `001A` (`bg3.piv`, speed `6`): Stonehenge circle, paired druids, and central altar.
  7. Scene `002C` (`bg4.piv`, then `bg5a.piv`, speed `6`): High Druid raising crescent amulet and invoking the cloud vortex with lightning flashes.
  8. Scene `002D` (`bg2a.piv` + `ov1.cel` phase 2, speed `6`): Knight drawing broadsword before Stonehenge.
  9. Scene `002F` (`bg3.piv`, speed `8`): Knight entering the Stonehenge circle.
  10. Scene `002E` (`bg5a.piv`, speed `6`): High Druid dubbing the kneeling knight.
  11. Caption `00AA` (`message.piv` + opening quest text list): opening quest caption screen.

  All scene script and text entry points are decoded at runtime from `program` (§12.42).

---

## 8. Palette Architecture

### 8.1 32-Colour Combat Playfield Layout (`mog`)
During combat, the 32-entry 5-bitplane palette (`0..31`) is assembled dynamically from `test`
pictures and `mog` palette tables:
- **Index `0`:** Transparent / background black (`0x000`).
- **Indices `1..5`:** HUD / shared metallic & stone greys from `test` picture 0.
- **Indices `6..8` (Knight Tunic/Plume Colours):**
  - Slot 0 (Red Knight): `6..8` = Crimson ramp.
  - Slot 1 (Blue Knight): `6..8` = Cobalt blue ramp.
  - Slot 2 (Green Knight): `6..8` = Emerald green ramp.
  - Slot 3 (Yellow Knight): `6..8` = Gold/amber ramp.
- **Indices `9..14`:** Creature-specific palette slots (loaded per monster type from `mog` tables).
- **Index `15`:** Blood crimson, shared by `blo.cel` and wound pixels.
- **Indices `16..28`:** Region scenery colours (`fo` Forest greens/browns, `gl` Glen stones/heather,
  `sw` Swamp murk/teals, `wa` Wasteland ochres/bones), loaded from the region's `test` picture (`1..4`).
- **Indices `29..31`:** HUD text & status bar highlight colours.

### 8.2 VBL Palette Effects (`render/palette_fx.py`)
Executed every 20 ms (50 Hz VBL):
- **Fade-in / Fade-out:** Steps each 4-bit `R, G, B` nibble toward the target palette or black
  (`0x000`) by `±1` per tick over 16 ticks (`320 ms`).
- **Colour Cycling:** Rotates a contiguous sub-range of palette entries every $N$ VBL ticks (used
  on water, lava, magic auras, and Moonstone glow).
- **Lightning / Hit Flash:** Temporarily overrides background/sky registers for `1..4` VBLs and
  restores the saved target palette.

---

## 9. Game State Records

Everything the simulation rules read or write is represented by clean Python domain dataclasses in
`src/harddaysengine/sim/` (`Actor`, `Inventory`, `Lair`, `MapNode`, `Job`, `Work`). Binary byte
offsets from `mog` remain documented here because fight scripts read and write actor fields via
`ScriptFieldAdapter` (`sim/script_adapter.py`, §7.2 opcodes `0xA8`, `0xC8`, `0xCC`) and decoded
tables in `mog` are indexed by those field layouts. Offsets are bytes from record start,
big-endian, 2-byte aligned; `u8/u16/u32` are unsigned, `s16` signed.

### 9.1 Pools

| Pool | Count | Record | Notes |
|---|---|---|---|
| Persistent actors | 5 | Actor (132 B) | Slots 0..3 are the four knights, slot 4 is the dragon. All five take part in the daily upkeep. |
| Inventories | 5 + 24 | Inventory (24 B) | One per persistent actor, one loot inventory per lair. |
| Fight pool | 20 | Actor (132 B) | Creatures, thrown daggers and other fight objects. A slot is in use while its first long is non-zero. |
| Jobs | 10 | Job (50 B) | One running script for one actor (§9.6). |
| Lairs | 24 | Lair (20 B) | Overworld encounters (§9.5). |
| Map nodes | 9 | MapNode (6 B) | Fixed places (§9.5). |

### 9.2 Actor record (132 bytes)

One layout serves knights, the dragon, creatures and fight objects.

| Off | Type | Field | Meaning |
|---|---|---|---|
| +0 | u32 | `active` | Non-zero while the slot is in use. Cleared when its job is killed. |
| +4 | u16 | `x` | Fight position, horizontal. |
| +6 | u16 | `height` | Height above the ground (the job's altitude). Knights 0. |
| +8 | u16 | `y` | Fight position, depth. |
| +10 | u8 | `facing` | 1 right, 3 left. Bit 1 mirrors horizontal motion. |
| +11 | u8 | `input_port` | 1 = port 0, 2 = port 1, 4 = no controller (AI). |
| +12 | u8 | `anim_phase` | Walk-cycle phase 0..3. |
| +13 | u8 | `anim_timer` | Countdown reloaded by the fighter step. |
| +14 | u32 | `hit_target` | Actor this one hit this frame (set by the contact pass). |
| +18 | u32 | `attacker` | Actor that hit this one this frame. |
| +22 | u32 | `idle_script` | Script taken when nothing else is chosen. |
| +26 | u32 | `after_hit_script` | Alternate script, used after a successful hit. |
| +30 | u32 | `hurt_scripts` | Table of 9 scripts indexed by the **attacker's** action. |
| +34 | u32 | `action_scripts` | Table of 9 scripts indexed by the actor's own action. |
| +38 | u32 | `frame_list` | The 5-entry cel list handed to the job. |
| +42 | u32 | `damage_table` | Base damage per own action, read when this actor hits. |
| +46 | u32 | `walk_scripts` | Indexed by `anim_phase * 4 + direction block` (0 sideways, 32 up, 64 down). |
| +50 | u32 | `defence_table` | Per attacker action: the own action that defends against it. |
| +54 | u32 | `kind` | 0..3 the four knights, 4 computer-controlled knight, 5 dragon. |
| +58 | u16 | `box_min_x` | Union screen box of this frame's draws (§4.2), left edge. Zero means the actor drew nothing that blocks. |
| +60 | u16 | `box_max_x` | Right edge. |
| +62 | u16 | `input` | Low byte bits: 0 right, 1 left, 2 down, 3 up, 4 fire. |
| +64 | u16 | `action` | Current action as a table byte offset: 0, 4, 8, ... 32 (§9.7). |
| +66 | u16 | `tile_x` | Map tile column (§11). |
| +68 | u16 | `tile_y` | Map tile row. |
| +70 | u8 | `strength` | Added to melee damage. Starts at 1. |
| +71 | u8 | `constitution` | Feeds maximum hit points. Starts at 1. |
| +72 | u8 | `endurance` | Feeds the move budget. Starts at 1. |
| +73 | u8 | `lives` | Starts at 5. One is lost per lost fight. |
| +74 | u16 | `gold` | Starts at 10. Compared as a signed word by the shops. |
| +76 | u8 | `daggers` | Starts at 10. |
| +77 | u8 | `type` | Behaviour type, a multiple of 4 that indexes the handler tables (§9.8). |
| +78 | u16 | `progress` | Points earned by victories, spent on stats at the temple. |
| +80 | s16 | `hp` | Current hit points. Starts at 20. `0xFFFF` marks dead. |
| +82 | u8 | `frog_days` | Curse countdown; the knight's turn is skipped while non-zero. |
| +83 | u8 | `recency` | Wizard-visit recency, minus 10 per day down to 0. `$FF` is the value a fresh or computer knight carries and is never decayed. |
| +84 | s16 | `hp_max` | Derived (§9.3). |
| +86 | u8 | `derived_endurance` | Derived (§9.3). The move budget is this value shifted left by 4. |
| +88 | u32 | `sword` | Item code `$16`..`$19` (§9.7). Starts at `$16`. |
| +92 | u32 | `armour` | Item code `$1B`..`$1E`. Starts at `$1B`. |
| +96 | u32 | `inventory` | Reference to this actor's Inventory. |
| +100 | u32 | `engaged_with` | The actor this one is after (dragon's target, a computer knight's opponent). Cleared at turn change. |
| +104 | u8 | `block_latched` | Domain boolean replacing bit 7 block latch (adapter bridges bit 7 at +104). |
| +105 | u8 | *(AI phases)* | Replaced by explicit `IntEnum` AI phase state machines on fight cells (`CasterCells`, `SnatcherCells`, `DrakeCells`, `DragonCells`, `GuardianCells`). |
| +106 | u16 | `cooldown` | AI action cooldown. Knight steps use the high byte, creature steps the whole word. |
| +108 | u32 | `name` | Reference to the NUL-terminated name. |
| +112 | u16 | `box_min_y` | Union screen box, top edge. |
| +114 | u16 | `box_max_y` | Bottom edge. |
| +116 | u16 | `reach_x` | AI: stops and attacks within this horizontal distance. |
| +118 | u16 | `too_close_x` | AI: backs away when nearer than this. |
| +120 | u16 | `depth_reach` | AI: depth tolerance for "same lane". |
| +122 | u16 | `hit_x` | Contact point of the last hit. |
| +124 | u16 | `hit_y` | Contact point of the last hit. |
| +126 | u16 | `map_x` | Overworld position, one pixel per step. |
| +128 | u16 | `map_y` | Overworld position. |
| +130 | u8 | `life_loss` | Non-zero makes the next day turnover take a life. |

Bytes +87 and +131 are unused padding bytes omitted from the domain `Actor` dataclass; the script
field adapter (`sim/script_adapter.py`) maps them as read-as-zero / ignore-writes for full 132-byte
VM compatibility. Domain logic accesses primary stats (`+70..+72`) via `StatKind` and the high byte
of `cooldown` (`+106`) via named `cooldown_byte` helpers.

### 9.3 Derived values

All arithmetic wraps at the stated width.

1. **Maximum hit points** (16-bit): `constitution * 10 + 20 * count(slot $06) + armour bonus + 10`,
   with armour bonus 0 / 10 / 20 / 30 for codes `$1B`..`$1E`. `hp` is then clamped down to it
   (signed compare). The same routine forces `sword` to `$19` when inventory slot `$04` is non-zero.
2. **Derived endurance** (8-bit): `endurance * 2 + armour bonus + 4`, with armour bonus 2 for
   `$1C` and `$1E`, otherwise 0.
3. **Overnight** (per actor, all five): unless `recency` is `$FF`, `recency` drops by 10 (floor 0)
   and `frog_days` by 1; then, if `hp < hp_max`, `hp += ((hp_max - hp) >> 2) | 1`, clamped to
   `hp_max`.
4. **Defeat**: a fighter whose `hp <= 0` after a fight gets `hp = hp_max` and loses one life.

### 9.4 Inventory (24 bytes)

Twelve 2-byte slots. The count is the byte at the even offset; the odd byte is unused. Slots
`$14` and `$16` are bit masks, every other slot is a count that wraps at 256.

| Slot | Role | Evidence |
|---|---|---|
| `$00` | Rest item: clears `life_loss`, restores `hp` to `hp_max`; at full health it adds a life instead (cap 5) | item-use handler |
| `$02` | Marks the knight's map position for a later return | item-use handler |
| `$04` | Sword of sharpness: forces `sword = $19` | stat recalculation |
| `$06` | Protection item: +20 `hp_max` per piece | stat recalculation |
| `$08` | Each piece shifts incoming damage right by one bit | damage routine |
| `$0A` | Gamble on the turn: doubles the move budget on a roll above 10 (roll range 0..100), else halves it and sets the bad-luck flag | item-use handler |
| `$0C` | Teleport gamble (good on a roll above 15) | item-use handler |
| `$0E` | Opens the exchange sheet 8 | item-use handler |
| `$10` | Opens the hand-over sheet 11 | item-use handler |
| `$12` | Scroll that lets the second knight avoid a duel; a luck gamble (good on a roll above 10) | duel prologue |
| `$14` | Keys, bits 0..3; `$0F` is all four | valley test |
| `$16` | Moonstones, bits 0..3, matched against the moon frame | damage and Stonehenge tests |

The display names of all slots are given in §12.6.

**Transfer order.** After a fight the winner takes from the loser's inventory in this slot order:
`$16, $14, $04, $06, $0E, $12, $08, $0C, $10, $00, $02, $0A`. If the loser still has lives, only
the first slot he owns moves (one piece, or the whole mask for `$16` / `$14`); if nothing moved,
the loser's gold is halved and the winner gets the other half. If the loser has no lives left,
everything moves (resetting `loser.sword = 22` when slot `$04` moves). A winner of type `$14`
takes half the loser's gold first and does not halve it a second time when no items move.

### 9.5 Lair (20 bytes) and MapNode (6 bytes)

**Lair** (24 records, each with its own loot inventory):

| Off | Type | Field | Meaning |
|---|---|---|---|
| +0 | u32 | `loot` | Reference to the loot Inventory. |
| +4 | u16 | `handler_offset` | Byte offset into the arena set-up table: which creature fight this lair starts (§10). |
| +6 | u16 | `creatures_left` | Written back after a fight: creatures still to come. |
| +8 | u16 | `gold` | The lair's gold. Cleared at set-up, filled by gold rolls, emptied on the loot sheet; non-zero keeps the lair on the map (§12.24 corrects the earlier name `occupied`). |
| +10 | s16 | `map_x` | Drawn position. Negative hides the lair. |
| +12 | s16 | `map_y` | Drawn position. |
| +14 | u16 | `param14` | Per-lair arena parameter, copied into the fight set-up. |
| +16 | u32 | `param16` | Per-lair arena parameter, copied into the fight set-up. |

Four lairs receive one key each (masks 8, 4, 2, 1) at campaign start.

**MapNode**: `s16 id, u16 x, u16 y`; the table of nine ends with a negative id.

| Id | Place |
|---|---|
| `$15`..`$18` | Home village of knight kind 0..3; each counts only for its own knight |
| `$19` | Highwood (town A) |
| `$1A` | Waterdeep (town B) |
| `$1B` | Stonehenge |
| `$1C` | Valley of the Gods |
| `$1E` | The wizard's tower |

The arrival list (§11) also uses kind 1 for a living knight, `$21` for a knight out of lives and
2 for a lair.

### 9.6 Job (50 bytes) and the active-fight block (22 bytes)

**Job**: one script running for one actor.

| Off | Type | Field | Meaning |
|---|---|---|---|
| +0 | u8 | `active` | Slot taken. |
| +1 | u8 | `running` | Script running. |
| +2 | u32 | `script` | Current script position. |
| +6 | u16 | `x` | Copied from the owner's `x` at spawn. |
| +8 | u16 | `height` | Copied from the owner's `height`. |
| +10 | u16 | `y` | Copied from the owner's `y`. |
| +12 | 10 B | `draw_state` | Screen position and size of the last draw. |
| +22 | u8 | `facing` | Copied from the owner's `facing`. |
| +24 | u32 | `owner` | The actor. |
| +28 | u32 | `frame_list` | The owner's cel list. |
| +32 | u8 | `type` | The owner's `type`. |
| +36 | u32 | `work` | 36-byte scratch block (loops, motion, armed jumps, second script). |
| +40 | u32 | `attack_list` | 80-byte list of this frame's attack draws. |
| +44 | u32 | `hurt_list` | 80-byte list of this frame's hurt draws. |
| +48 | u16 | `paused` | Toggled by the pause routine. |

**Active-fight block**:

| Off | Type | Field | Meaning |
|---|---|---|---|
| +0 | u32 | `current` | The acting knight / first fighter. |
| +4 | u32 | `opponent` | The second fighter; absent in a creature fight. |
| +8 | u8 | `fight_active` | 1 while the fight loop runs. |
| +14 | u16 | `player_count` | Number of human players. |
| +16 | u8 | `end_timer` | Post-fight delay in fight frames, decremented as a byte. |
| +18 | u16 | `moon_frame` | 45..49, the picture frame of the moon. |
| +20 | u16 | `moon_subcount` | 0..3; one step per round, wrapping advances the day. |

The moon frame for lunar index 0..7 is read from an 8-byte table in `mog` `S_4`; the sequence it
holds is 45, 47, 46, 48, 49, 48, 46, 47. Frame 45 pairs with moonstone bit 1, frame 46 with bits 0
and 3, frame 49 with bit 2.

### 9.7 Actions and equipment codes

`action` values (table byte offsets): `$00` idle; `$04`, `$08`, `$14`, `$18` strikes; `$0C` dagger
throw; `$10` defend; `$1C` block; `$20` heavy strike (damage doubled).

Swords: `$16` long (+0 damage), `$17` broad (+2), `$18` claymore (+3), `$19` sharpness (+5).
Armour: `$1B` padded, `$1C` mail, `$1D` plate, `$1E` battle.

### 9.8 Behaviour types (`type`, +77)

| Value | Actor |
|---|---|
| `$00` | Flyer ("Be") |
| `$04` | Mudmen |
| `$08` | Guardian demon |
| `$0C` | Knight in a fight |
| `$10` | Knight on the map |
| `$14` | Dragon / black-knight fight type |
| `$18`, `$1C` | Trogg with axe (two variants) |
| `$20` | Trogg with spear |
| `$24` | Ratmen |
| `$28` | Dragon in flight on the map |
| `$2C` | Object of the dragon arena |
| `$30` | Balok |
| `$34` | Thrown dagger |
| `$40` | Troll |

---

## 10. Fights

A fight is a loop over at most ten jobs (§9.6). Each job runs one fight script (§7.2) for one
actor (§9.2). The script produces the actor's sprites, its isolated attack and hurt lists, and its
motion; a per-type **handler** chooses the next script. `sim/` implements this section; `app/` only
reads the emitted draw lists and sound requests.

Numeric parameters (hit points, reach, colours, spawn lists, step sizes, wave cut tables) are
decoded at runtime from the user's `mog` executable (§10.15); values mentioned below document the
standard game rules.

### 10.1 Ways into a fight

| Entry | Trigger | Set-up | After the fight |
|---|---|---|---|
| Creature lair | Node menu on a lair | Arena of the lair's `handler_offset` (§10.3) | Lost: temple sheet. Won: +1 progress, loot sheet. `creatures_left` is written back to the lair. |
| Knight meets knight | Node menu on another knight, or a computer knight's arrival | Both knights get type `$0C`; the first uses port 1 (`input_port` 2), the second port 0 (`input_port` 1); a computer knight keeps its own type | Meeting sheet for the winner, temple sheet when both lost (§12) |
| Dragon | The dragon touches the current knight on the map | Dragon arena | Hoard sheet on a win; the turn is used up |
| Valley guardian | The valley with all four keys | Guardian arena (§10.3, last row) | §12 |
| Practice | Title menu | Knight 0 on port 1 against knight 1 on port 0, player count forced to 2 | Back to the title |

With the travel mark set (§11) a lair is looted without a fight.

### 10.2 Common set-up

Every creature arena starts the same way, in this order:

1. Show the next line of the loading-text cycle on `message.piv`.
2. Build the arena picture for the current **region code** (0 glen, 4 forest, 8 swamp, `$C`
   wasteland; §4.3 composes it, where the arena file prefixes `gl`, `fo`, `sw`, `wa` are its
   region indices 1, 0, 2, 3) and its obstacle table. The **low edge** is the largest `y` of
   the obstacle records, starting from 30.
3. Free all 20 fight-pool actors, all jobs and all dagger trajectories, and clear the brawler's
   gloat latch (§10.20).
4. Place the attacker: the current knight becomes the first fighter at `x = 250`, `height = 0`,
   `y = 100`, facing left (3); its script tables are set to the knight tables (§10.9) and a job
   starts with the knight's **enter** script.

### 10.3 The creature arenas

Nine set-up routines, reached through a table that a lair's `handler_offset` indexes. Each one
sets, in this order: optional region override, common set-up (§10.2), creature cel set and sound
bank, pokes into the knight's script tables, the wave cells, wave scaling (§10.6), the first
wave (§10.5), the fight palette for its scene code (§10.13).

| Arena | Creature type | Cel files (creature frame list) | Alive at once / in all | First wave | Next creature | Scene code | Notes |
|---|---|---|---|---|---|---|---|
| Flyer | `$00` | `be1.c`, `be2.c` | 1 / 3 | whole list | alternating | `$00` | Three pokes: knight action 28 and hurt entries 28 and 32 |
| Mudmen | `$04` | `Mudmen1.CEL`, `Mudmen2.CEL` | 1 / 2 | one entry | alternating, one at a time | `$04` | Forces region code 8 |
| Trogg, axe | `$18` | `TROGGAxe1.CEL`, `TROGGAxe2.CEL` | 1 / 3 | whole list | alternating | `$18` | |
| Trogg, axe (second kind) | `$1C` | same | 1 / 3 | whole list | alternating | `$18` | Shorter reach |
| Trogg, spear | `$20` | `TROGGSpear1.CEL`, `TROGGSpear2.CEL` | 1 / 3 | whole list | alternating | `$20` | Pokes knight actions 16 and 28 |
| Ratmen | `$24` | `RATMEN1.CEL`, `RATMEN2.CEL` | 2 / 2 | whole list | alternating | `$24` | One extra creature object is on the field from the start; pokes knight actions 16 and 28 |
| Balok | `$30` | `Balok1.CEL`, `Balok3.CEL`, `Balok2.CEL`, plus `KN5.ob` | 1 / 2 | whole list (one entry at `x = -60`, facing right) | one at a time | `$30` | Pokes the target's hurt entry 8 |
| Troll | `$40` | `TROLL1.CEL`, `TROLL2.CEL`, plus `KN5.ob` | 1 / 1 | one entry | alternating | `$40` | Never more than two alive; pokes the target's hurt entry 8 |
| Guardian | `$08` | `Demon1.CEL`..`Demon4.CEL` | 1 / 1 | the guardian itself | none | `$08` | Own routine: default obstacle table, pokes the knight's hurt entry 32, reserves a second record |

The dragon fight loads `DRAGON1.CEL`, `DRAGON2.CEL`, `DRAGON5.CEL` plus `KN5.ob` and uses scene
code `$14`. Knight duels load `HE1.ob`..`HE3.ob` and use scene code `$0C`.

A creature cel set is tagged with its type so a repeat fight skips the load; Mudmen, dragon and
guardian always reload. The knights' frame list holds `KN1.ob`, `KN2.ob`, `KN3.ob` in slots 0..2
and `KN4.ob` (the weapon set, the one with a hit set) in slot 3; slot 4 takes `KN5.ob` in the
fights that load it. Slot order per creature is decoded directly from the arena loaders
(§10.15).

A **poke** replaces one entry of the knight's action or hurt script table for this fight, which
is how a knight gets creature-specific reactions (being grabbed, being carried).

### 10.4 Creature record initialisation

When a creature is spawned, its type's initialiser fills the new actor: `action_scripts`,
`hurt_scripts`, `damage_table`, `walk_scripts`, `frame_list` (the creature list), `type`,
`input_port = 4`, `idle_script`, `after_hit_script`, `reach_x`, `too_close_x`, `depth_reach`,
`hp` and `hp_max`. A creature whose AI plays fixed scripts by itself leaves `action_scripts`
unset.

Examples that pin the model: the first axe Trogg has reach 100, too-close 90, depth 5 and 20 hit
points; the second kind reach 70 and too-close 65. The Ratmen have 5 hit points, reach 40,
too-close 30, and their initialiser also rewrites two entries of their damage table; at moon
frame 45 they get 7 hit points and stronger entries, at frame 49 they get 12.

### 10.5 Spawning

- **Spawn lists** are records of four words `{x, height, y, facing}` in `mog` data. Spawning one
  creature takes the next free fight-pool actor (zeroing all fields via `Actor.clear()` before
  marking `active = 1`), copies the four words, runs the initialiser and starts a job with the
  actor's idle script. `alive_now` goes up by one. Killing or ending a job releases any keyed
  trajectory slots held by that owner (`release_flight`).
- **Entry lane.** Starting a job overrides the actor's `y` with one of three depth lanes. A
  counter steps 1, 2, 3, 1, ... (increment, mask with 3, skip zero). With `E` the arena's low
  edge and `g = 200 - E` (16-bit):
  - counter 3: `E + (g >> 1) - 47`
  - counter 2: `E + (g >> 2) - 47`
  - counter 1: `E + (g >> 1) + (g >> 2) - 47`
- **First wave.** "Whole list" spawns `max_alive` consecutive entries. "One entry" uses the
  alternating routine once. In the Ratmen arena, when wave scaling raises `max_alive` to 4
  (`strength > 3` and `hp_max >= 60`, §10.6), the fourth entry of the original spawn list places
  that initial Ratman on-screen near the left edge rather than off-screen.
- **Alternating** flips a toggle and spawns the first or the second entry of its list, so
  creatures enter from alternate sides.
- The Ratmen arena additionally spawns one object of type `$28` at the first lane before the
  wave, running a fixed script.

### 10.6 Wave size

The arena sets `max_alive` and `total`; scaling then adjusts them for the current knight:

1. If `strength > 3`: `max_alive += 1`.
2. If `hp_max >= 30`: `total += 1`. If `hp_max >= 60`: `max_alive += 1`. If `hp_max >= 90`:
   `total += 1`.
3. In a lair fight `total` becomes the lair's `creatures_left`.
4. Arenas that spawn one at a time force `max_alive = 1`; the Troll caps it at 2.
5. If `total > 0`: compute the knight's damage for action 8 (§10.11) as a class 0..7 and look up
   a signed cut in an 8 x 8 table (creature row by damage class) in `mog` data. `total - cut` is
   stored only if it is positive.

### 10.7 The fight frame

One fight frame lasts 6 VBLs (§7.1). Before the first frame: action latch, warning jobs and key
state are cleared, `fight_active = 1`, and the creature jobs' pause flags are toggled. Each
frame, in this order:

1. **Job pass** (§10.8): handlers choose scripts.
2. **Script tick**: every running job executes its script up to the next frame marker (§7.2),
   in ascending depth order, filling draw, attack and hurt lists and the actors' bounding boxes.
3. Flip the screens.
4. **Contact pass** (§10.10): links attackers and victims for the next job pass.
5. Draw pass.
6. Low-health warning (§10.14).
7. End test: while `fight_active`, a first fighter with negative `hp` clears `fight_active` and
   sets `end_timer = 50`. The pause key waits for another key.
8. Wait for the frame budget.

The loop runs while `fight_active` is set, then keeps running frames while `end_timer` counts
down to zero (a byte decrement, so a timer of 0 would run 256 frames). Afterwards: defeats are
settled (§9.3), the turn's move budget is marked spent, the bad-luck flag is cleared, all jobs
are freed, and a lair fight writes `total` back to the lair's `creatures_left`.

### 10.8 Job pass

For every active job: if its owner has neither a `hit_target` nor an `attacker` link **and** its
script is still running, nothing happens. Otherwise the handler for the job's type is called
with the owner and returns one of:

- **keep**: leave the job alone;
- **end**: free the job and clear the owner's `active`;
- **a script** plus position and facing: the job restarts on that script at that position.

So a handler runs when a blow landed or was taken, or when a script reached its end marker.
Every animation is one complete move.

Handlers by type: knight `$0C`; flyer `$00`; brawler `$18`, `$1C`, `$20`; caster `$24`; dragon
`$14`; dragon-arena object `$2C`; drake (Balok) `$30`; dagger `$34`; idle object `$28`; snatcher
(Mudmen) `$04`; guardian `$08`; stalker (Troll) `$40`; computer knight `$10`.

### 10.9 The knight handler

Default next script: `idle_script`. Then, first match wins:

1. `attacker` set: the hurt reaction for the attacker's type (§10.11).
2. `hit_target` set: the hit reaction (carry on, stop, or be hurt back by a dragon in flight).
3. Read the joystick word of the knight's port into `input`; `action = 0`. No input: idle.
4. If this knight is the confused one (a failed scroll gamble), swap up with down and left with
   right.
5. **Fire held**: look up the direction bits (fire bit removed) in the action table for the
   knight's facing (right-facing or left-facing, §7.2); opposing direction bits or out-of-range
   indices fall back to action `0` (idle). The result is the new `action`, and the next script is
   `action_scripts[action]`.
6. **Otherwise walk.** `anim_phase = (anim_phase + 1) & 3`. Step sizes come from three 4-entry
   tables in `mog` indexed by the phase: up moves `y` by minus the up step, down by the down
   step; right sets facing 1 and moves `x` by the side step, left sets facing 3 and moves by its
   negative. Then, in order: the movement probe (§10.10) clears blocked direction bits, the arena
   clip clears more, the obstacle probe clears more. The remaining bits are applied (up, down,
   left, right; the direction block is 32 for up, 64 for down, and 0 as soon as a sideways bit
   moved). If nothing moved, the phase is restored and the idle script plays. Otherwise
   `block_latched` is cleared and the next script is
   `walk_scripts[direction block + phase * 4]`.

The knight tables set at arena entry are the tables of §7.2 (idle, after-hit, nine actions, nine
hurt reactions, walk blocks, damage and defence tables).

### 10.10 Contact, movement probe, clipping

**Contact pass.** Clear every actor's `hit_target` and `attacker`. For each active job, for each
entry of its attack list, test against each hurt entry of every *other* active job whose depth is
within 10 (§4.1), using the contact test of §4.2. The first hit stores the victim in the
attacker's `hit_target`, the attacker in the victim's `attacker` and the contact point in the
victim's `hit_x` / `hit_y`; the scan then moves to the next job (its remaining attack entries are
not tested). Finally both lists of every job are emptied. An attacker cel without a registered
hit set never hits.

**Movement probe.** For a mover with horizontal step `s` and facing `f`, start with all four
directions allowed. For every other active job's owner with a non-zero `box_min_x` and
`hp > 0`:

- If the two depths are within 10, and the mover is not beyond the other on its facing side (the
  mover's `x` is not greater when facing right, not smaller when facing left): if the mover's
  x-box shifted by `s` overlaps the other's x-box and the y-boxes overlap, the facing direction
  is blocked.
- If the depth difference is at most 20 and both the unshifted x-boxes and the y-boxes overlap:
  down is blocked when the mover is behind (smaller depth), up when it is in front.

Interval overlap is the original's interval test (§10.17, contact test step 2).

**Arena clip.** Left is cleared when `x + 25` (facing right) or `x - 25` (facing left) is below
10, right when it is above 320, down when `y + 9 > 155`, up when `y < 30`.

**Obstacle probe.** Every wall segment (§4.3) the mover would touch clears the matching
direction bit; the exact test is §10.19.

### 10.11 Damage and blocking

**Damage dealt** by an attacker's current action: the entry of its `damage_table` for `action`,
plus `strength`, plus the sword bonus (§9.7); doubled for action `$20`; doubled once more when
the attacker holds a moonstone matching the moon frame (bits 0 or 3 with frame 46, bit 1 with 45,
bit 2 with 49). 16-bit arithmetic.

**Protection:** the result is shifted right by the defender's count in inventory slot `$08`
(shift count modulo 64; 16 or more gives 0).

**Blocking:** the defender's `defence_table` gives, per attacker action, the action the defender
must be in to stop it. A defender in the `$1C` stance blocks once and sets the block latch; the
latch is released by walking. Two fighters facing each other in the required action parry, with
the clang sound.

**Hurt reaction of a knight.** A table with one row per attacker type decides whether the block
check runs, how hit points are taken (the attacker's computed damage, or a flat number for the
flyer, drake, spear Trogg, stalker, guardian and dragon), side effects, and which script plays:
normally `hurt_scripts[attacker's action]`, for some creatures a fixed script. The rows are
specified with their handlers in §10.16.

**Death.** Nothing outside the scripts kills an actor. Every hurt script contains the
"jump if owner dead" opcode, which branches to a death sequence that calls the death-accounting
routine (§10.12) once and ends with the kill opcode. A hurt-table entry of zero makes the handler
return **end**: the actor is freed without death accounting.

### 10.12 Death accounting and the end of a fight

Scripts call four fight-level routines through the engine-call opcode:

- **A fighter died.** If the first fighter's `hp <= 0`, end the fight. Otherwise `alive_now -= 1`
  and `total -= 1`; if `total <= 0` and `alive_now == 0`, end the fight; else, while
  `alive_now != max_alive` and `total > 0`, call the arena's next-creature routine.
- **End the fight.** If still active: `end_timer = 35`, `fight_active = 0`.
- **Mark the first fighter dead:** `hp = 0xFFFF` (signed `-1`).
- **Pause all** creature jobs (used by grab sequences).

A second fighter's death is therefore signalled only through scripts; the end test of §10.7
looks only at the first fighter.

### 10.13 Fight palette

Built when an arena finishes its set-up, from the 32 colours of the region's object sheet
(§4.3: `test` picture 0 for glen and forest, 2 for swamp, 3 for wasteland):

1. Copy the sheet's palette.
2. Entries 9..15 take the seven colours of the **scene code** (§10.3). Scene `$0C` (a duel)
   instead puts the second fighter's three class colours at 9..11. Scenes `$18` and `$20` pick
   one of three sets by region code (`$C`, 0, others). Scene `$14` (dragon) also sets 29..31.
   Scene `$40` sets six colours. Scene `$08` (guardian) takes 23 colours from a table.
3. Fade out, copy the clean background to both screens.
4. Entries 6..8 take the first fighter's class colours, by `kind`: 0 blue, 1 orange, 2 green,
   3 red, anything else the dark black-knight set.
5. Unless the scene is `$08`: region codes 8 and `$C` set entries 1..4 to a fixed four-colour
   set; then entries 16..28 take the 13 colours of the region's table (one table each for 0, 4,
   8, `$C`).
6. Entry 0 is black. Entry 15 is blood red unless the scene is `$14`.
7. Fade in to the result.

Entry 5 and, outside the dragon scene, 29..31 always stay the sheet's own. The four region
tables hold the same 13 colours as entries 16..28 of the region backdrop pictures (`test`
pictures 7, 4, 6, 5 for codes 0, 4, 8, `$C`), which is how the code-to-region order above was
established and is what the real-disk test checks.

### 10.14 On-screen feedback

The fight has no bars, numbers or score. When the first fighter's `hp` is 10 or less, three
palette jobs start pulsing entries 6, 7 and 8 between their colour and a warning colour of the
knight's class. In a duel (arena kinds `$0C` and `$10`) the opponent's low health pulses entries
9, 10 and 11 the same way. Each pair of warnings starts once per fight.

### 10.15 Reading the fight data from `mog`

Script tables, spawn lists, step tables, region palette tables, and the wave cut table are read
from `mog` data hunks. Per-arena parameters (hit points, reach, alive/total counts, scene colours,
and class colours) are decoded at runtime from `mog` hunk 0 via `assets/mog_code.py`:

- The decoder identifies `mog` by the CRC-32 of hunk 0 and validates expected binary structure and
  relocation targets before reading each operand; a mismatch raises a descriptive error rather than
  guessing.
- Relocated 32-bit pointers (script addresses) resolve through the hunk's relocation table to
  target hunk offsets.
- An unknown hunk-0 CRC raises an error naming the supported versions.

**Bounded table-init reader (`assets/mog_code.py`).** Supports both validated operand extraction
and bounded evaluation of `mog`'s table-initialization sequences (decoding relocated table pointers,
immediate record fields, and fixed fill loops) into immutable records. Any unexpected encoding or
missing terminator raises an error.

**Table extents.** Each creature table is bounded to its nominal size (9 entries for action, hurt,
damage, and defence tables; 24 entries for walk tables — three blocks of four phase scripts, a
zero terminator, and three unused entries) or to the next adjacent table boundary, whichever comes
first.

**Decoded arena assets (`assets/fight_defs.py`):**

| Arena | Creature list slots 0..4 (`*` = with hit set) | Knight slot 4 | Sound bank |
|---|---|---|---|
| Flyer | `be1.c`*, `be2.c` | | `Be.a` |
| Mudmen | `Mudmen1.cel`*, `Mudmen2.cel` | | `Mu.a` |
| Trogg, axe (both kinds) | `TroggAxe1.cel`, `TroggAxe2.cel`* | | `Tr.a` |
| Trogg, spear | `TroggSpear1.cel`, `TroggSpear2.cel`* in slots 1..4 | | `Tr.a` |
| Ratmen | `Ratmen1.cel`*, `Ratmen2.cel` | | `Ra.a` |
| Balok | `Balok1.cel`*, `Balok3.cel`, `Balok2.cel` | `Kn5.ob` | `Ba.a` |
| Troll | `Troll1.cel`*, `Troll2.cel`* | `Kn5.ob` | `To.a` |
| Guardian | `Demon2.cel`*, (unchanged), `Demon3.cel`*, `Demon4.cel`, `Demon1.cel` | | `Gu.a` |
| Dragon | `Dragon1.cel`*, `Dragon2.cel`*, (unchanged), (unchanged), `Dragon5.cel`* | `Kn5.ob` | `Dr.a` |
| Duel (type tag `0x0C`) | `He1.ob`, `He2.ob`, `He3.ob`, `kn4.ob`* | | |

The knight loader fills the knight list with `kn1.ob`..`kn4.ob` (`kn4.ob` with its hit set), all
five effect slots with `blo.cel`, and loads `kn.a`. Handler offsets 12, 16, and 56 of the arena
table start a duel. The frame-set lists of opcode `0xC0` are, in order, knight, creature, map, and
effect lists.

Decoded structural notes:
- The Troll's hurt table entries are marked as non-script (`-1`) because the Troll handler plays
  its fixed hurt script directly (§10.27).
- Balok and Guardian handlers drive fixed scripts rather than indexed action/walk tables.
- The dragon arena pokes knight hurt entries 4, 8, 20, and 32 and spawns two type-`0x2C` linked
  objects at `(5, 0, 80)` and `(5, 0, 120)`.
- Opcode `0xAC` with `armed == 0` disarms the secondary script; its zero address is not followed
  by the script walker.
- Balok spawns one at a time, so its initial wave spawns only the first entry of its list.

Acceptance check: `tests/adf/test_fight_defs_adf.py` walks every script reachable from each
creature, arena object, knight table, and poke, asserting that every draw names a loaded slot and
a valid frame inside that cel.

### 10.16 Per-handler specifications

The knight's hurt-rule rows and each creature handler are specified in §10.19–§10.31:

| Handler | Types | One-line behaviour |
|---|---|---|
| Knight hurt rules | victim `$0C` | One row per attacker type (§10.11) |
| Brawler | `$18`, `$1C`, `$20` | Walks up to the target and picks one of three attacks by distance; the spear type thrusts (§10.20) |
| Caster | `$24` | Keeps its distance, throws daggers, grabs the first fighter and drops or slams it |
| Snatcher | `$04` | Appears beside the first fighter, walks up, grabs and carries it off |
| Flyer | `$00` | Crosses the arena between `x = -50` and `380` at the target's depth |
| Stalker | `$40` | Follows the first fighter and strikes when in reach |
| Drake | `$30` | Pounces in a dagger-style arc, grabs, flings |
| Guardian | `$08` | Lunge, strike or jump by distance, then a grab |
| Dragon and its object | `$14`, `$2C` | Walk, then melee or breath, or a flight arc, in two phases |
| Computer knight | `$10` | Chooses between guarding and attacking by distance, last action and odds |
| Dagger | `$34` | Runs its script along a trajectory until it leaves the screen or hits |
| Idle object | `$28` | Clears its links and keeps its script |

The knight's rows, the knight handler in exact form, the dagger and the hop are §10.19; the
brawler and the approach helpers are §10.20.

### 10.17 The script engine

This subsection is the exact model `sim/` implements. Where it differs from §7.2, this text wins
(the differences are listed at the end). Every number is 16-bit and wraps unless stated.

**Coordinates.** A job keeps three words: `x`, `height` and `depth`. They mirror the owner's `x`
(+4), `height` (+6) and `y` (+8, the depth). `height` is 0 on the ground and **negative in the
air**. A draw lands on screen row `depth + height + dy`. The sort key is `depth`.

**Job.** Besides the §9.6 fields, a job carries its own work block, its attack list and its hurt
list. These belong to the job record and move with it when the table is sorted. The ten job
records stay in a fixed table whose order is the order of every pass and of every owner lookup.

**Work block.** Loop 1 (count, active, return position), loop 2 (count, active, return position),
a deferred jump (target, armed), the second script (armed, script), the motion block (flags,
active, steps left, vertical speed and limit, horizontal speed and limit, return position), and
an unused parameter byte. Resetting it clears everything except the second script's armed flag
and script.

**One engine tick**, in this order:

1. **Sort**: bubble the ten records by `depth`, an unsigned compare; two neighbours swap while the
   later one is smaller; repeat until a sweep swaps nothing. Inactive records take part.
2. **Second-script pass**: for each record in table order that is active, not paused and has its
   second script armed, run a *copy* of the job whose `height` is 0, whose script is the second
   script, with a fresh `Work()` block and empty `attack`/`hurt` lists, after clearing the
   bounding-box cells. Changes to the copy are thrown away; writes to the owner (pokes, kill,
   write-back) are real.
3. **Main pass**: for each record in table order that is active and not paused (a job whose
   script has ended still runs), clear the job's own `attack` and `hurt` lists and the box cells
   (armed flag and the four edges to 0), then run the job.

**Running a job** executes instructions from the job's script position until a frame marker. A
script position of 0 means "nothing": the run stops at once without a write-back. Instructions:

- **Draw** (`$00`..`$7F`, 6 bytes). The cel is entry `(op & $1F) / 4` of the job's frame list
  (entries are longs, so `op & $1F` is a byte offset; `op` bits 5 and 6 are ignored). The frame's
  width `w` and height `h` come from its directory entry. The frame's current state stands for
  the number 1 when it is in its stored orientation (flag byte 1, §3.2) and 3 when mirrored; if
  that number differs from the job's facing byte, the frame is mirrored in memory first (the
  state toggles; it is per frame and shared by every job that draws it). A facing other than 1
  or 3 therefore toggles the frame at every draw. Screen
  `x = job.x + dx` when facing bit 1 is clear, otherwise `job.x - dx - w`; screen
  `y = dy + height + depth`. The job remembers `x`, `y`, `w`, `h` and the frame. Unless flag bit 6
  is set the box grows (below). If flag bit 7 is set and the gore-off flag is on, nothing else
  happens. Otherwise: the text flag takes flag bit 5; with bit 4 the cel is stamped into the
  background picture, without it the draw is entered in the restore list; with bit 1 an attack
  entry `{cel, frame, x, y}` is appended to `job.attack`, with bit 0 a hurt entry is appended to
  `job.hurt`; and the cel is drawn on the screen. The run continues with the next instruction.
- **Box growth.** If the box is not armed, all four edges take `x` / `y` and it becomes armed.
  Then, with signed compares: `min_x = x` unless `x > min_x`; `max_x = x + w` unless that is
  smaller than `max_x`; the same for `y` with `h`.
- **`$FF` frame marker** (2 bytes `$FF next`), checked in this order, the first that applies ends
  the run:
  1. Loop 1 active: count down; if not zero, go to the loop-1 position. If zero, loop 1 is cleared.
  2. Motion active: count down the steps (byte); if the result is not negative (signed byte),
     take one motion step. Otherwise clear `motion_active` and fall through.
  3. Deferred jump armed: disarm it and go to its target.
  4. `next = $FF`: if loop 2 is active, count down; if not zero, go to the loop-2 position.
     Otherwise loop 2 is cleared and the script has **ended** (`running = 0`). The script position
     stays on the marker, so a job that is run again meets the same marker.
  5. `next = $FE`: as in 4, but if loop 2 does not repeat the script moves on by 2.
  6. Anything else: the script moves on by 2.

  Every case ends with the **write-back**: owner `x`, `height`, `y`, `facing` take the job's
  values and owner +58 / +60 / +112 / +114 take the box cells.
- **`$FD`** goes to the motion return position, **`$FE`** to the loop-2 position, and the run
  continues there (both 1 byte). A return position of 0 stops the run without a write-back.
- **`$80 f`**: facing becomes `f`, or facing bit 1 toggles when `f = $FF`. The owner's facing is
  written at once.
- **`$84 m target`**: `m = 3` jumps now; any other `m` arms the deferred jump.
- **`$88 n`**: loop 1 starts after this instruction with count `n`. With `n = 0` the count is the
  low five bits of the free-running VBL counter, and 1 if those are 0. (Not the random number
  generator.)
- **`$8C p n f vy vyl vx vxl`**: motion active with `n` steps, flags `f` and the speeds and
  limits; its return position is the next instruction, where the run continues.
- **`$94 n`**: loop 2 starts after this instruction with count `n`.
- **`$98 _ target`**: jump if the gore-off flag is on.
- **`$A0 f dx dh dd`**: with `f` bit 6, `x`, `height`, `depth` are set to the three words.
  Otherwise `x` moves by `dx`: added when (`f` bit 0 set and facing is not 3) or (`f` bit 0 clear
  and facing is 3), subtracted otherwise; `height` moves by `dh`, subtracted with `f` bit 3;
  `depth` by `dd`, subtracted with `f` bit 5. No clipping.
- **`$A4 id`**: sound effect `id` (§6.2).
- **`$A8 s off value`**: write the low byte (`s` bit 0), the low word (`s` bit 1) or the long of
  `value` into the owner at signed offset `off`. Offsets address the §9.2 bytes, so byte 63 is the
  low byte of the word at +62. A long written at a script field holds a script address.
- **`$AC a target`**: the second script becomes `target`, armed when `a` is not 0.
- **`$B0 _ routine`**: call an engine routine (§10.18) with the owner, the job's frame list and
  its position and facing; the script moves on by 6 *after* the call returns (as for `$B8`).
- **`$B4 _ target`**: if the owner's `hp` (signed) is 0 or less, jump and reset the work block.
- **`$B8 _ target`**: spawn an object running `target` (§10.18).
- **`$BC`**: clear the owner's `active` long, clear the job's `active` and `running`, release any
  trajectory slots held by the owner, move on by 2 and continue (the run goes on until a marker).
- **`$C0 n`**: the job's frame list becomes frame-set list `n - 1` (§10.15, 1 = knight, 2 =
  creature, 3 = map, 4 = effect); the owner's `frame_list` (+38) too.
- **`$C4 _ target`**: find the first record in the table, active or not, whose owner is the
  acting knight (active-fight block +0); jump if there is one and its facing equals this job's.
- **`$C8 s off target`** / **`$CC s off target`**: read a byte, word or long of the owner as for
  `$A8`; jump if it is zero / non-zero.
- **`$D0`**: reset the work block.
- **`$90`, `$9C` and `$D4`..`$FC`**: unassigned opcodes; the run stops without a write-back.

**Motion step.** Vertical speed is `vy & $FF` and horizontal speed is `vx & $FF` (independent;
vertical high bytes never carry into horizontal motion).

- Flag bit 1 (fall): `height += vy`. If `height` is now 0 or more (signed), it becomes 0 and bit 1
  is cleared. Otherwise, unless flag bit 5 is set, if the low byte of `height` is below `vy_limit`
  (signed bytes) `vy` becomes `(height << 1) & $FF`.
- Otherwise flag bit 0 (rise): `height -= vy`; unless bit 5, if `vy` is above `vy_limit` (signed
  bytes) `vy` is halved (`vy >> 1`).
- Flag bit 4 moves `x` by `vx` in the facing direction (subtract when facing bit 1 is set), flag
  bit 2 opposite to it; after each move, unless bit 7, if `vx` is above `vx_limit` (signed) `vx`
  is halved (`vx >> 1`).
- Unless flag bit 6, the script goes to the motion return position.
- If none of the moves happened, motion is no longer active.

**Contact pass** (§10.10, exact form). Clear the links (§10.18). For each active job in table
order, for each entry of `attacker.attack`: for each *other* active job whose `depth` is within 10
(`|a - b|` as a 16-bit difference, then a signed compare with 10) and each entry of `victim.hurt`:
if the attacking cel has a hit set (§4.2), run the contact test; on a hit write the links and
contact point and continue with the next attacking job. Then every job's `attack` and `hurt` lists
are cleared. The **contact test** of attacking cel `A`, frame `fa` at `(xa, ya)` against hurt cel
`D`, frame `fd` at `(xd, yd)`:

1. `m` is `A`'s width for `fa` if that frame is currently mirrored, else 0. The hit record of
   `fa` (§4.2) has `count`, `max_dx`, `max_dy` and the points. A count of 0 never hits.
2. Coarse x: the interval `[xd, xd + width_d]` against `[x0, x0 + max_dx]`, where `x0 = xa`, or
   `xa + m - max_dx` when `m` is not 0. Coarse y: `[yd, yd + height_d]` against
   `[ya, ya + max_dy]`, 16-bit values compared as unsigned. The interval test of `[a0, a1]`
   (defender) and `[b0, b1]` is: if `b0 < a0` it passes when `b1 >= a0`; else if `b0 < a1` it
   passes; else if `b1 < a0` it fails; else it passes when `b1 < a1`. So `b` ending on `a0` counts
   and `b` starting on `a1` does not. Either failing: no hit.
3. For each point `(px, py)`: compute `gate_x = xa + m - px` when `m` is not 0, else `xa + px`,
   and `cy = ya + py`. Skip the point unless `xd <= gate_x < xd + width_d` and
   `yd <= cy < yd + height_d` (signed). Test `D`'s frame mask at local coordinates
   `(gate_x - xd, cy - yd)` in its current orientation (mirrored or not, §3.2), enforcing strict
   bounds `0 <= x < width_d` and `0 <= y < height_d` (no scanline wraparound). Any opaque pixel is
   a hit with contact point `(gate_x, cy)`.

**Lists.** Each job owns isolated `attack: list[ListEntry]` and `hurt: list[ListEntry]` lists (no
shared 80-entry buffer or cross-job spillover). A job's lists are cleared at the start of its main
pass and again after `contact_scan()`.

**Corrections to §4.1 and §7.2.** Screen y is `depth + height + dy` with `height` negative in the
air (§4.1 had `depth - height`). The `$88` random count comes from the VBL counter, not the PRNG.
Motion flag bit 0 lowers `height` (rises) and bit 1 raises it to 0 (falls); §7.2 had them
swapped and clamped the rise. A jump-if-dead reset and the `$D0` reset keep the second script.
`$C0` also writes the owner's frame list. A draw's flag bit 2 is not a mirror bit: mirroring
follows the job's facing alone.

### 10.18 Job plumbing and engine routines

**Record pool.** The fight pool holds 20 records (handles `6..25`). Allocating a fight actor takes
the first pool record whose `active` long is 0, clears all fields via `Actor.clear()`, and sets
`active = 1`. When all 20 are taken, allocation raises `FightError`.

**Starting a job.** The first record in table order whose `active` byte is 0 gets: a cleared work
block, the script, the owner, the frame list, `x`, `height`, `depth`, facing and type;
`active = running = 1`. With no free record nothing happens.

**Spawning an actor** (used by `$B8` with type `$28`, and by the arena set-ups): allocate a cleared
record; its `x`, `height`, `y`, `facing` and `frame_list` take the given values, both links are
cleared, `active = 1`, `type` is set; then start a job for it.

**Owner lookup.** The first record in table order whose owner is the actor, active or not. The
pause toggle flips the found job's `paused` word; the kill clears its `active` and `running`,
clears the owner's `active` long, and releases any trajectory slots owned by that actor; the restart
clears its work block and sets script and `running`.

**Clearing links.** Both links (`hit_target`, `attacker`) of the dragon record, all 20 pool records
(`6..25`), and the four knights (`1..4`) are cleared.

**Job pass** (§10.8, exact form). For each active job in table order: skip it if its owner has
neither link and its script is still running. Otherwise call the handler for the job's type
byte. *Keep* leaves the job alone; *end* clears the job's `active` and `running`, clears the
owner's `active` long, and releases any trajectory slots held by that owner; a script restarts the
job on it with the returned `x`, `height`, `depth` and facing and `running = 1`. The work block is
**not** reset on a restart.

**Idle object** (`$28`): clear both links of the owner and keep.

**Engine routines.** A `$B0` operand is the address of a routine in `mog` code. The decoder
identifies every supported routine by hunk, offset, and entry instruction word and maps it to a
symbolic name; an unrecognized address raises an error at decode time. `Fight` (`sim/fight.py`)
dispatches each `RoutineCall` by name through `Fight.routines`. If a synthetic or minimal `Fight`
instance does not register a called routine name, the call is recorded in
`FrameOutput.skipped_calls` (name, owner, and arguments) and skipped without halting.

The fight-level routines built into `sim/fight.py` are:

| Routine | Effect |
|---|---|
| A fighter died | §10.12 |
| End the fight | §10.12 |
| Mark the first fighter dead | `hp = 0xFFFF` of the active-fight first fighter |
| Pause all | Toggle the pause word of the job of every pool record except the "kept" record (the one whose job keeps running during a grab), then of the dragon record |
| Set the gloat latch | The brawler's gloat latch becomes 1 (§10.20). The knight's "down hard" script calls it, so a knight that goes down hard is never gloated over |

All remaining named routines are registered by their owning subsystems: sound pickers and
sound-only routines (§10.32), `dagger_throw`, `hop`, and `hop_step` (§10.19), the drake/dragon
counter (§10.28, §10.30), and the three guardian routines (§10.29).

"A fighter died" calls the arena's next-creature routine while `alive_now != max_alive` and
`total > 0`. If a call does not increase `alive_now`, `Fight` raises `FightError` rather than
looping indefinitely.

### 10.19 Knight control, daggers and the hop

This subsection is the exact model of the knight handler (type `$0C`), the knight's reactions to
being hit and to hitting, the thrown dagger (type `$34`), and the engine routines `dagger_throw`,
`hop` and `hop_step`. It refines §10.9 to §10.11; where they differ, this text wins. Words are
16-bit and wrap; "signed" compares read them as two's complement.

**Fight cells used here** (besides §10.12 / §10.18): the joystick word of each port; the demo
flag (nothing in the original's attract mode dies by these rules); the confused knight and its
on-flag (§11, a failed scroll gamble); the moon frame (§9.6); the arena's wall table (§4.3); the
hop facing byte, the hop table and the hop counter.

**Tables.** A record's script and number tables (`hurt_scripts`, `action_scripts`, `walk_scripts`,
`damage_table`, `defence_table`) are tables of longs addressed by a byte offset: an action is its
own offset (§9.7), a walk entry is `block + phase * 4`. The knights share one set of tables, so a
poke (§10.3) reaches both knights of a duel. An offset that is not a multiple of 4 or lies past
the table raises an error.

**Knight handler.** The next script starts as `idle_script`; the exit hands the job the record's
`x`, `height`, `y` and `facing`. In order:

1. `attacker` set: the **hurt rule** of the attacker's type (below).
2. `hit_target` set: the **hit rule** of the target's type (below).
3. `action = 0`; `input` takes the joystick word of the record's port (port 0 when `input_port`
   is 1, port 1 otherwise). A zero word: idle.
4. The confused knight, while the on-flag is set: if either vertical bit is set both vertical bits
   are flipped, then the same for the two horizontal bits.
5. Fire (bit 4): the index `input` without bit 4 picks a word from the action table of the
   facing (the left table when `facing` is 3, else the right table; 11 words each, indices `0..10`,
   with no overlap into the opposite-facing table). Opposing direction bits (`LEFT | RIGHT` or
   `UP | DOWN`) or any index `>= len(table)` fall back cleanly to action `0` (idle). That word is
   the new `action` and the next script is `action_scripts[action]`.
6. Otherwise walk. The phase is saved, then `phase = (phase + 1) & 3`. With the step tables of
   §10.9 indexed by the new phase: up gives `dy = -up[phase]`, else down gives `dy = down[phase]`;
   right sets `facing = 1` and `dx = side[phase]`, else left sets `facing = 3` and
   `dx = -side[phase]`. The input is masked by the movement probe (with `dx` and the new facing),
   then cleared further by the arena clip and the obstacle probe. Then each remaining bit is applied
   in the order up, down, left, right: up and down add `dy` to `y` and set the block to 32 / 64,
   left and right add `dx` to `x` and set the block to 0. If no bit remained, the saved phase is
   restored and the script is idle. Otherwise `block_latched` is cleared and the next
   script is `walk_scripts[block + phase * 4]`.

A joystick cannot press opposing directions together; guarding those combinations in `_fire`
prevents out-of-range table reads and falls back cleanly to action `0`.

**Movement probe** (exact form of §10.10). The mask starts as `$1F`; `f = facing & 3`. For each
active job in table order whose owner is not the mover, has a non-zero `box_min_x` and `hp > 0`
(signed): if the depths are close (§10.17), the side test runs: with `f = 1` it applies only when
the mover's `x` is not greater than the other's (signed) and clears bit 0; otherwise only when it is
not smaller, clearing bit 1; it clears the bit when the interval test (§10.17) passes for
`[box_min_x + dx, box_max_x + dx]` against the other's x box and for the two y boxes (+112 /
+114). Then the vertical test: `d = y - other.y`; when `d >= 0` (signed) the bit is 3 (up), else
bit 2 (down) and `d = -d`; when `d` is not above the probe distance (20, signed) and the two
unshifted x boxes and the two y boxes pass the interval test, the bit is cleared.

**Arena clip.** `e = x + 25`, or `x - 25` when facing bit 1 is set; `f = y + 9` (signed words).
`e < 10` clears left, `e > 320` clears right, `f > 155` clears down, `f < 30` clears up.

**Obstacle probe.** `lo = box_min_x + dx`, `hi = box_max_x + dx`, `limit = y + dy + 47`. For each
wall `{x1, x2, y_w}` of the arena table: if `[x1, x2]` against `[lo, hi]` passes the interval
test, and `[30, y_w]` against `[box_max_y, box_max_y + 1]` passes too, the facing direction is
cleared (left when facing bit 1 is set, unless `hi < box_min_x`; right otherwise, unless
`lo > box_max_x`; signed compares). Independently of the second test, but only for walls that
passed the first, `y_w >= limit` (signed) clears up. An empty wall table tests nothing.

**Rule dispatch.** Two tables in `mog`, both indexed by a type byte and filled by one routine at
start-up, name the rule of each type: one for the type of the attacker, one for the type of the
target. A type with no entry in the dispatch table raises an error. The
supported version fills them like this:

| Types (hurt table) | Rule | Types (hit table) | Rule |
|---|---|---|---|
| `$00` | flyer | all listed hurt types except `$28` | carry on |
| `$04`, `$34` | contact | `$28` | hurt by the target as by a dragon in flight |
| `$08` | guardian | | |
| `$0C`, `$10` | knight | | |
| `$14` | dragon | | |
| `$18`, `$1C` | axe | | |
| `$20` | spear | | |
| `$24` | Ratmen | | |
| `$28` | dragon in flight | | |
| `$2C` | dragon object | | |
| `$30` | drake | | |
| `$40` | stalker | | |

**The common ending** of a rule ("hurt script"): the next script is `hurt_scripts[attacker's
action]`. **Taking hit points** subtracts a word from `hp`. "Face away" sets `facing` to the
attacker's facing with bit 1 flipped. "Restart the attacker on S" gives the attacker's job a
cleared work block, script `S` and `running = 1` (§10.18); the knight's own result is then 0
(**end**: the knight's job is freed, §10.8).

**Block check** (returns blocked or not). `need = defence_table[attacker's action]` (low word).
If `need` differs from the knight's `action`: not blocked. If the knight's `action` is `$1C`: blocked
only when `block_latched` is false, and then `block_latched` is set. Otherwise: not blocked
when both face the same way; else blocked, with the clang sound (`$11`).

**Hurt rules** (amounts are the supported version's; all are read from `mog`):

- **Contact.** `hp > 0`: take the attacker's contact damage (below), then the hurt script.
  Otherwise the next script is the "down" script, or the "down hard" script when the attacker's
  action is 8.
- **Knight.** `hp <= 0`: the "down hard" script. Otherwise the block check; blocked:
  `action_scripts[own action]`; else as contact.
- **Axe.** `hp > 0`: the block check; blocked: `action_scripts[own action]`; else take the raw
  `damage_table[attacker's action]` of the attacker (no strength, no sword, no moonstone), then the
  hurt script. `hp <= 0`: "down hard" when the attacker's type is `$18`, else "down" (the axe
  rule's own pair of script operands).
- **Spear.** The block check always runs; blocked: the spear-parry script. Else take 3. If the
  knight has no `hit_target`, `hp <= 0` afterwards and the demo flag is off, restart the attacker
  on the spear-kill script. Otherwise the hurt script.
- **Ratmen.** Attacker action 4: take the low word of the attacker's `damage_table` entry 1, set
  `life_loss = 1`, next the curse script. Action 8: take entry 2, next the Ratmen-strike script.
  Any other action: as contact.
- **Flyer.** Take 5. If the knight has no `hit_target`, `hp <= 0` afterwards and the demo flag is
  off: restart the attacker on its kill script (one for facing the same way as the knight, one for
  facing it). Otherwise the next script is the flyer-hurt script of the same pair of cases.
- **Guardian.** Attacker action `$20`: take 10 and face away. Action 4: take 8 and face away.
  Otherwise take 10. Then the hurt script.
- **Stalker.** Take 7. If the attacker's action is `$20` and `hp <= 0` afterwards: the flung
  script. Otherwise the hurt script.
- **Drake.** Attacker action 8: face away. Take 5, then the hurt script.
- **Dragon.** `y` becomes the attacker's `y` minus 1. Attacker action 4: the amount is 20.
  Otherwise the amount is 30 and the **attacker's** `action` becomes `$20`. Take the amount after
  protection, then the hurt script (so a flight blow plays the heavy-blow reaction).
- **Dragon in flight.** As the dragon's second case, without the depth change.
- **Dragon object.** The amount is the attacker's type byte minus 10 (34 for type `$2C`). Take it
  after protection; the hop facing becomes 1 and the hop table the dragon object's; `facing = 3`;
  next the object-hop script.

**Hit rules.** *Carry on*: if the target's type is `$0C` or `$10`: with the target's `hp > 0`, a
target in action `$1C` gives **keep**; with `hp <= 0`, the knight's own action 8 gives keep unless
the demo flag is on. Then, for every type: a target in action `$18` gives keep; otherwise the next
script is `after_hit_script`. *Hurt by the target as by a dragon in flight*: the dragon-in-flight
hurt rule with the target as the attacker.

**Contact damage** (exact form of §10.11): the low word of `damage_table[action]`, plus
`strength`, plus the sword bonus (each `(code, bonus)` pair of the original is tested in turn
against `sword`: `$17` +2, `$18` +3, `$19` +5); doubled for action `$20`; doubled once more for
the first moonstone pair that matches: bit 0 with frame 46, bit 3 with 46, bit 1 with 45, bit 2
with 49, against the attacker's inventory slot `$16` and the moon frame. A record without an
inventory (a dagger) has no moonstones; a record without a damage table (the spear Trogg) counts
its entry as 0 (§10.20). **Protection**: the amount shifted right by the knight's
count in inventory slot `$08` taken modulo 64; 16 or more gives 0.

**Dagger throw** (`dagger_throw`, called from a knight's action-`$0C` script): the thrower's
`daggers` byte drops by 1 (wrapping); a record of type `$34` is spawned (§10.18) at the calling
job's position and facing with its frame list, running the dagger script; it gets the dagger
damage table (in `mog` code; 3 per entry) and `action = $0C`.

**Dagger handler** (type `$34`). With a `hit_target`: **end**. Facing 1: while `x < 330` (signed)
the next script is the dagger flight script, else end. Other facings: while `x > 0` (signed) the
flight script runs; for all `x <= 0` the dagger ends flight.

**Hop.** `hop` sets the hop counter to `0xFFFF`. `hop_step`, called by the owner's script each
frame of a throw: the counter increments by 1; the owner's `input` becomes 0 and its `facing`
takes the hop facing. With hop facing 1, bit 0 (right) is set, the arena clip runs, and if bit 0
survived the owner's job `x` rises by the word at `counter * 2` of the hop table; with any other
hop facing, bit 1 (left) is set and `x` drops by that word. The hop table lies in the script hunk.

**Read from `mog`** (`assets/fighter_rules.py`): decodes the step tables, action tables, clip,
probe and obstacle limits, damage amounts, clang sound id, sword/moonstone pairs, dagger bounds,
fixed scripts, hop table, dagger damage table, and rule dispatch tables from the user's `mog`
executable. Action codes and type bytes are §9.7 / §9.8 constants.

Invariants: out-of-bounds table indices and missing rules raise errors cleanly, and an empty wall
table tests nothing.

### 10.20 The brawler: Troggs

This subsection specifies the handler for types `0x18`, `0x1C` (axe Troggs) and `0x20` (spear
Trogg), and the **approach helpers** shared with other creature handlers (`sim/fight_ai/approach.py`).
Words are 16-bit and wrap; signed comparisons read them as two's complement, with `abs16(v)`
negating negative 16-bit values (`sim/m68k.py`). Numeric parameters are decoded at runtime from
`mog` (`assets/creature_rules.py`); action codes and type bytes are §9.7 / §9.8 constants.

**Fight cells used here.** The **target** is the first fighter (§10.12). The **gloat latch**
(a word) is cleared by the common set-up (§10.2). This handler sets it, and so does the engine
routine "set the gloat latch" (§10.18), which the knight's "down hard" script calls. The **approach cells**
are scratch words the helpers pass between each other: `dx`, `dy`, `dy_override`, `near`,
`block` and `vertical`. The **random generator** is the one of §11.2, shared with the map. The
**cool-down** is the high byte of the record's word at +106. Only that byte is read or written.

**Handler result.** The handler builds a **next script**, which starts as `idle_script`. Its exit
turns the value into the job-pass result of §10.18: `$FFFFFFFF` is **keep**, 0 is **end**, and any
other value is that script at the record's `x`, `height`, `y` and `facing`.

**Handler.** In order:

1. `attacker` set: the **hurt branch**.
2. `hit_target` set: the **hit branch**.
3. Otherwise **think**, clearing the brawler's own `input` and `action`.

**Hurt branch.** The cool-down becomes 0. The attacker's type picks the amount:
- `$0C` or `$20`: the attacker's contact damage (§10.19), with no protection.
- `$34`: 3.
- Any other type: nothing happens and the result is the idle script.

The amount is subtracted from `hp`. The next script is `hurt_scripts[attacker's action]`, where a
zero entry ends the job (§10.11). The handler never tests `hp`: death comes from the hurt
script's "jump if owner dead" branch.

**Hit branch.** The next script is `after_hit_script` and the cool-down becomes 10. Then the
target's type decides:
- **Not `$0C`:** think, clearing the brawler's own `input` and `action` without modifying the
  target record. The next script stays `after_hit_script` unless think changes it.
- **`$0C`, with no `hit_target` of its own and `hp <= 0` (signed):** the next script becomes
  `$FFFFFFFF`. A spear Trogg while the demo flag is off then kills the target's job (§10.18) and
  plays the spear-finish script. Nothing further applies.
- **Then, for a spear Trogg:** the next script becomes `idle_script`. An axe Trogg keeps the
  next script as it stands, so it repeats `after_hit_script` while the knight stands, and keeps
  its job (`$FFFFFFFF`) once the knight is down.

**Think.** The brawler's own `input` and `action` become 0. Then:
1. Call **approach**, which returns a flag and a distance `d`.
2. Flag set: if `near` is 0, **walk**. Otherwise `d = |x - target.x|` and **decide**.
3. Flag clear: decide with the returned `d`.

**Decide** (`d` and the record's numbers are compared signed). In order:
1. `d <= too_close_x`: walk.
2. Target `hp <= 0`. With the demo flag on, the next script stands (no change). Then
   `d > 100`: walk. The gloat latch is set: stand. The cool-down is not 0: subtract 1 from it
   and stand. Otherwise set the gloat latch and **strike**.
3. The cool-down is not 0: subtract 1 from it and stand.
4. Spear Trogg: `d > reach_x` walks. Otherwise the cool-down becomes 20, `action` becomes 4,
   and the next script is the **thrust** script (a fixed script; the spear Trogg has no action
   table).
5. Axe Trogg with `d <= 100`: one percent draw (§11.2). A draw above 30 strikes. Otherwise the
   first fighter's `action` decides: `$10` (defend) goes to the heavy test, anything else
   strikes.
6. **Heavy test**: `d > 120` walks. Otherwise the cool-down becomes 10, `action` becomes `$20`,
   and the next script is `action_scripts[$20]`.

**Strike** sets the cool-down to 10 and `action` to 8, and the next script is
`action_scripts[8]`. "Stand" leaves the next script as it is.

**Approach** (also used by the dragon). It works on the record and the target:
1. `dx`, `dy`, `near` and `dy_override` become 0.
2. `facing` becomes 1 when `x < target.x` (signed), else 3.
3. `vertical` becomes 0.
4. `|target.y - y| <= depth_reach` (signed) sets `near = 1`. Otherwise one input bit corrects
   the depth and sets `vertical = 1`: down (bit 2) when `y <= target.y` (signed), up (bit 3)
   when the record is further down.
5. With `e = target.x - x` and `a = |e|`:
   - `a <= too_close_x` (signed): left (bit 1) when `e >= 0` (signed), else right (bit 0). The
     record backs away. Return flag 1 (the distance returned is `e`, which think never reads).
   - Otherwise `a <= reach_x`: return flag `vertical` with distance `a`.
   - Otherwise right when `x < target.x` (signed), else left. Return flag 1 with distance
     `reach_x`.

The input bits are ORed into the record's `input`, which think clears first.

**Walk.** If the low byte of `input` is 0, the next script stands. Otherwise the **step
helpers** run for the bits that are set, in the order up (bit 3), down (bit 2), right (bit 0),
left (bit 1). Each helper reads the walk phase masked to `0..3` (`p & 3`) and the entry of its step
table at byte offset `(p & 3) * 4`, an `{x, y}` word pair. Each of the three step tables (side, up,
down) is bounded to 8 words (4 valid `{x, y}` pairs) with no reads past the table into adjacent
tables or code. Each helper sets a **block** (0, 32 or 64) and a phase step `s`:

| Helper | `dx`, `dy` | Also | Block | `s` |
|---|---|---|---|---|
| Up | up table `x`, minus up table `y` | `dy_override = -5` | 32 | +1 |
| Down | down table `x`, down table `y` | `dy_override = 5` | 64 | +1 |
| Right | side table `x`, side table `y` | `dy = dy_override` when that is not 0 | 0 | see below |
| Left | minus side table `x`, side table `y` | `dy = dy_override` when that is not 0 | 0 | see below |

For the two side helpers, `s` is +1 when the bit of the facing direction is set (right for
facing 1, left otherwise), so the record walks forwards. It is −1 otherwise: the record backs
away and the walk cycle runs backwards. A later helper replaces the block and `s` of an
earlier one. Then the **step** runs:

1. Phase advance: `p = (p + s) & 3`, repeated until `walk_scripts[block + p * 4]` is not 0. The
   axe Troggs' sideways block has three phase scripts, so phase 3 is skipped. The implementation
   raises after four tries on a block with no script.
2. The block is stored. `input` is masked by the movement probe of §10.19, using `dx` and the
   record's facing. No arena clip and no obstacle probe run.
3. Nothing left in `input`: the phase becomes 0 and the next script is `idle_script`.
4. Otherwise `dx` becomes 0 when neither side bit survived, and `dy` becomes 0 when neither
   vertical bit survived. The next script is `walk_scripts[block + p * 4]`. Then `x += dx` and
   `y += dy`.

**What a Trogg fight looks like.** A Trogg turns to face the knight. It walks along the depth
axis until it is within `depth_reach` of the knight, and sideways until it is within
`reach_x`. It backs away when the knight is closer than `too_close_x`. Within reach, it either
waits out its cool-down on the idle script or attacks. An axe Trogg mostly strikes (action 8);
it swings the heavy blow (`$20`) only when the knight defends or the knight is out of strike
range but within 120. A spear Trogg always thrusts. After a knight is down, an axe Trogg strikes
it once (the gloat) and then stands. A spear Trogg whose blow lands on a downed knight kills the
knight's job and plays its finishing script.

**Read from `mog`** (`assets/creature_rules.py`): decodes the handler thresholds (`100`, `120`,
`30`), cool-downs, action codes, defend action, dagger damage (`3`), fixed thrust and spear-finish
scripts, bounded 4-phase `{dx, dy}` step tables, and vertical `dy_override` values at runtime.

**Invariants:**
- A phase advance that finds no script raises cleanly instead of looping indefinitely.
- A record without a damage table (such as the spear Trogg) contributes `0` as its base damage
  table entry in contact damage.

---

### 10.21 Presenting the engine output

The app consumes the `Fight.step` output once per fight frame. It sends the draws to the
presenter in their emitted order: the second-script pass followed by the depth-sorted main
pass (§10.17). Screen Y is already projected and is not a new sort key. Cel names and frame
indices must resolve exactly; missing files and out-of-range frames are errors.

The presenter retains two indexed 320 by 200 buffers: the background with permanent stamps,
and the most recent displayed frame. At the start of a new frame it copies the background
to the displayed frame. It draws each cel onto the displayed frame, and also onto the
background when `stamp` is set. In particular, a later stamp must remain above an earlier
ordinary draw on the current frame. Ordinary draws disappear on the next frame unless
redrawn; stamps remain. Transparency is index 0 and drawing is clipped to the game viewport.

Draw positions are unsigned 16-bit words; the presenter interprets them as signed coordinates
for clipping. The `mirrored` flag is the orientation captured at that individual draw, not
the frame's final shared orientation after the engine tick. Unmirrored decoded pixels use
the disk header's horizontal shift (§3.2). Reversing the decoded visible pixel width gives
the same mirrored visible position as reversing the aligned row and subtracting the
mirrored header's padding shift. Decoded cels are never modified by presentation.

Reading or displaying the retained frame does not advance jobs, handlers, PRNG, stamps or
palette effects. `app/` owns frame pacing, entry and outcomes (§10.22, §10.24). The audit's
single-opponent fixtures exercise the real knight and brawler handlers
with a deterministic joystick bot; their positions, knight equipment and health are test
setup, not campaign defaults or wave rules.

### 10.22 Campaign host boundary

The host loads a fight's immutable executable definitions once, resolves lair handler offsets
through the decoded arena table, and passes the session's four persistent Actor records,
dragon record, inventories and original-generator instance into each new Fight. Job and
actor changes during combat belong only to that Fight. Input is the original five-bit
right/left/down/up/fire word; a normalized horizontal or vertical axis cannot set both
opposing direction bits. Scene rendering reads the retained frame of §10.21.

Combat, map, sheet and place screens all share the session's four persistent `Actor` records and
`Inventory` instances directly, with no separate shadow knight record or fight-entry translation.

The session owns a single `Rng` instance seeded once and shared across the overworld and every
fight; no fight is reseeded on entry. Unsupported arena handlers are rejected before any fight is
activated, with an explicit unavailable status. They are not replaced with another creature.
Without original assets there is no synthetic gameplay fallback; tests inject synthetic
script engines and records explicitly.

The host bridge samples the two ports each PAL tick and consumes a fight frame every six ticks.
After the engine clears `fight_active` it continues frames while the decoded end timer counts down
as a byte. Full arena setup (enter script, spawn lanes, wave scaling, negative-health end test,
low-health palette jobs, lair write-back, and post-fight loot/temple screens) is specified in
§10.24.

Fight replay snapshots contain all actor records, job positions, work blocks, per-job attack/hurt
lists, box/mirror state, mutable tables, inventories, ports, PRNG, fight state, spawn cursor and
PAL-frame phase. Snapshots contain values rather than callbacks or asset bytes.

Human duels start the first fighter on the knight frame list and the second on the decoded
duel/creature frame list (`He1.ob`..`He3.ob` and shared `kn4.ob`, §10.15), with ports as in
§10.1. Practice forces the blue and orange classes and returns to the title after either
fighter's death script and the post-fight delay. Replay metadata stores the roster at the
start of recording; menu changes to the roster are reproduced by replaying input. The
headless CLI loads the resolved disk directory, so disk-backed gameplay can be replayed
without a window. Omitting the optional disk directory from the Python helper retains the
asset-free menu/map test mode, with fights explicitly unavailable.
The main CLI uses `--headless-ticks` for this simulation. To render inspector frames
offscreen, use `--inspect-assets --headless-frames N`. Supplying `--headless-frames`
without selecting the inspector is a usage error.

### 10.23 Ratmen caster and shared flight slots

This specifies the single-target handler for type `0x24` and the shared trajectory engine
(`sim/fight_ai/caster.py`, `sim/trajectory.py`). All amounts, distances, waits, and fixed scripts
are decoded at runtime from `mog`. Action/type codes and flag meanings are structural constants.
Arithmetic wraps at the record width unless a comparison says otherwise.

**Shared state.** The fight owns caster state (`CasterCells` with explicit `CasterPhase` and
encounter flags for initial throw, slam, and victim held), a word wait between attacks, extracted
flight-aim state (`FlightAimState`: distance, steps, arc), a reusable flight request, and six
trajectory slots. The active-fight second record is needed for the initial throw. These are shared
across Ratmen and cleared on fight construction. A slot is keyed by actor handle; the request has
owner, start and destination `x/depth/height`, steps, and arc. Ratmen move their own actor along
these trajectories; these are separate from the knight's type-`0x34` dagger objects.

**Handler priority.** Start with the actor's idle script. An attacker link takes precedence over a
hit link; otherwise think. Think always clears self's `action`. Explicit phase states are evaluated
in priority order: flight (close-hop or long flight) -> grabbed -> release -> throw victim -> hold
-> slam -> choose a new action.

**Choosing an action.** Face the first fighter. Within the actor's depth reach, stand while the
victim-held or slam encounter flag is set or the first fighter has non-positive HP; otherwise a
nonzero shared wait is decremented and self stands. With horizontal distance at most 40 choose
action 8 and its fixed strike script; at most 50 choose action 4 and its strike script. Otherwise,
or outside depth reach, begin a throw. There are no PRNG draws in the caster handler.

**Starting and aiming.** Clear self's action and phase. If the initial-throw encounter flag is
already set, aim at the first fighter. Otherwise mark initial throw active, set the whole cooldown
word to 30, and request a flight from self at height -20 to the second record's job `x`,
`depth + 3`, and `height`, for 14 steps with arc 0 (missing job coordinates default to zero). Start
the flight, enter flight phase, and choose the flight script.

Aim chooses destination `x` as `target.x - reach` when the wrapped `x` difference is nonnegative,
otherwise `target.x + reach`; other destination coordinates are the target's. It writes
`self.map_x` to destination `x` and `self.map_y` to target depth. Distance is the signed maximum of
the word absolute `x`/`depth` differences. Aim arc is `distance >> 1` (minimum 3 when not above 2),
steps `distance >> 3` (at most 4 forces steps 4 and arc 10), and self's whole cooldown becomes the
aimed step count. For the flight request only, halve steps with a minimum of 8. At aimed distance
`<= 40`, enter close-hop flight phase, replace arc by 2, start the flight, and advance the upward
walk block's phase; otherwise start it and select the flight script.

**Flight and hold.** One trajectory step writes self's position. A missing slot returns the old
coordinates and counts as completed. On completion, if not carrying the initial-throw tag, zero
height, return to idle phase, and return idle. If tagged as initial throw, enter hold phase and
immediately run hold. In flight advance the upward walk block when `height <= -10`, the sideways
block otherwise. Hold decrements the whole cooldown word. At zero return to idle phase, clear the
initial-throw flag, and aim again; otherwise use the near hold script below distance 60, the far
hold script at 60 or more. Phase advance uses §10.20 without movement probes.

**Hurt.** Only an attacker of type `0x0C` directly wounds self; other types enter think and clear
self's action. When grounded, attacker action `0x10` or `0x1C` resets phase and height, sets HP to
`-1`, and selects the first death script. Any other action subtracts the attacker's computed
contact damage and selects the hurt table entry indexed by the attacker's action. When in flight,
attacker action `0x18` selects the second death script with the same resets; other actions subtract
the attacker's damage, reset phase/height, and choose the airborne hurt script. Death accounting is
performed by the script, never directly by the handler.

**Hit.** Another Ratman enters think, clearing self's action. When in flight, an already-active
victim-held flag continues flight; otherwise enter grabbed phase, set victim held, set cooldown to
sign-extended `byte(victim.endurance + 6)`, zero height, pause the victim's job, and select the
grab script. When in hold phase, enter slam phase, set the slam flag, pause the victim, and choose
the slam-start script. Otherwise keep the current job by default, reset phase, and set shared wait
15. When facings match, flip the **first fighter's** record and job. Action 8 or 4 replaces keep
with its matching counter script. The Ratman-type check precedes flight/grab checks.

**Grab/release/throw/slam.** The escape/counter input is always joystick port 1's fire + down,
independent of the first fighter's input-port byte. In grab, that input transitions to release and
chooses escape; otherwise decrement cooldown, choosing grab while nonzero and transitioning to
throw with the wind-up script at 0. Release toggles the first fighter's pause, clears its links,
restarts its after-hit script, clears victim held, and ends self's job. Throw clears victim held
and sets cooldown 17; request a flight from `self.height - 90` to `x + 150`, same depth and
original height, 17 steps, arc 120. Transition to flight, reset phase 0, and set displayed height
`-70`. Set the first fighter's job facing to self's, clear that fighter's links, subtract 5 HP, and
restart its idle script if the true signed subtraction is positive, its fall script otherwise;
toggle its pause and use the thrown script. In slam, port 1 fire + down subtracts the first
fighter's contact damage from self and uses the struggle script while the true signed difference is
positive. Otherwise unpause the first fighter, clear its links, restart its released script, clear
slam, and use the drop script. Without that input, squeeze takes 1 HP from the first fighter per
handler call and chooses the finishing script when the true signed subtraction is non-positive.

**Trajectory arithmetic.** Slots hold owner, remaining steps, vertical speed and acceleration,
`x`/`depth` deltas, and `x`/`depth`/`height` positions. All stored words wrap. `x`/`depth` use
10.6 and `height` 8.8 fixed point. Choose the first slot whose owner is the requested owner **or
zero** (a free slot preceding a matching one wins). Let `N` be steps and `D` be the signed word
difference `start_height - dest_height`. Using truncating integer division (`sim/m68k.py`):
- If `|D| <= 5`, let `H = (N + 1) >> 1`, `V = word(2 * udiv(word(arc << 8), H))`, and
  `accel = low_word(udiv(s32(V), H - 1))`.
- Otherwise if `D >= 0`, `V = word(2 * sdiv(D << 8, N))`, `accel = word(sdiv(s32(V), N - 1))`.
- For `D < 0`, `V = 0` and `accel = -sdiv(s32(word(2 * sdiv(D << 8, N))), N - 1)`.
`x`/`depth` deltas divide `s32(word((destination - start) << 6))` by `N` with signed truncating
division. Initialize positions to `word(x << 6)`, `word(depth << 6)`, `word(height << 8)`. Each
step subtracts `accel` from velocity, subtracts the **old** velocity from height, and adds
horizontal deltas. Return arithmetic shifts of the stored words (6/6/8), then decrement remaining
steps; zero frees the slot and signals completion.

**Arena wiring and limits.** Ratmen's decoded idle object is created before the creatures, on its
decoded frame set and script, at `x = 160`, `height = E - 200`, `depth = E`, `facing = 1`, with
`E` the largest wall depth (at least the knight clip's top edge). It becomes the fight's second
record. Moon-frame variants of §10.4 replace the spawn HP and shared damage table. Snapshots
include caster cells, second handle, flight aim/request, and slots. A full slot pool, division by
zero, or quotient overflow raises cleanly. A walk block without a usable phase raises (§10.20).
Killing or freeing a Ratman clears its pooled actor via `Actor.clear()` and releases any trajectory
slots it owned (§10.5, §10.18). Ratmen scripts also invoke two decoded sound pickers (§10.32).

### 10.24 Host setup, warnings and settlement

This section clarifies §10.2, §10.5, §10.6, §10.7, and §10.14 for fight setup, spawn lanes, wave
scaling, low-health warnings, and post-fight settlement (`sim/fight_setup.py`, `app/fight_runtime.py`).

**Order and lanes.** Copy the current caller's knight stats before arena setup. The knight enters
with its decoded enter script, consuming the first lane; creature jobs consume subsequent lanes,
including replacements. The lane counter is session-owned, wraps through `1, 2, 3`, and is included
in replay state. Each lane calculation wraps word operations. Ratmen's fixed anchor uses lane 3's
computed depth and `height = depth - offset` without advancing the counter. The first-wave list has
enough decoded entries for the scaled maximum. A single-entry arena calls its alternating routine
once. Before the first frame toggle only pool/dragon job pauses; the knight's enter script later
calls pause-all to release them. Duel fighters both use enter scripts and lanes; the second starts
at decoded `x = 30`, `facing = 1`. Fresh fights clear pool, job, and trajectory state.

**Scaling clarification.** Strength is a signed byte, maximum HP a signed word. Apply §10.6
threshold bonuses, optional lair count override, and arena concurrency limits in that order. With
positive total, set the knight's action to 8 and compute contact damage. Add the logical word
`hp_max >> 2` (wrapping); logically shift the sum right by one; subtract decoded base 6 (wrapping);
clamp negative results to zero and values `>= 16` to 15; logically shift right by one to obtain
column `0..7`. Apply the arena's decoded signed cut only if the true signed difference is positive,
then store the wrapped word. No PRNG draws occur here.

**Timing and warnings.** Sample ports each VBL and advance one frame per decoded budget (6 VBLs).
After that frame's script, contact, and draw work, register warnings, then test the first fighter's
signed HP: negative while active starts the decoded death delay (50); zero alone does not trigger
this end test. If inactive after the frame, decrement the timer immediately, including the frame
that ended the fight; zero wraps to 255. Script-driven end uses its separately decoded delay (35).
Retain the final frame until the caller returns.

Warnings start once for `hp <= 10` (decoded threshold) and persist even if health recovers. The
first fighter owns palette entries `6..8`; a duel's second owns `9..11`. Targets are decoded colour
runs by knight kind (`0, 1, 2, 3`, other), independent of arena/region colours. Each VBL after
registration steps every RGB nibble by one toward its target (period 1); arrival swaps target and
saved starting colour. Warning jobs are palette state, separate from the ten script jobs, and
appear in snapshots. Pausing suspends fight and warning advancement with no catch-up on resume.

**Caller boundary.** On completion settle both participating knight records once: signed `hp <= 0`
restores `hp` to maximum and decrements the byte life count. Preserve a defeat mask (first bit 0,
second bit 1) before restoring health. A lair writes `total` back even on loss; a first-fighter
lair win increments its progress word. Spend the turn and clear bad luck, then free script jobs and
warning ramps. Practice returns to title for either loser.

### 10.25 Mudmen snatcher

Single-target handler for type `0x04` (`sim/fight_ai/snatcher.py`). All thresholds, step tables,
and fixed script addresses are decoded at runtime from `mog`.

The target is always the first fighter. Each call starts with the idle script and clears input. An
attacker takes priority: subtract its contact damage, set animation timer to 20, and choose the
fixed hurt script. A hit target instead has its job's pause bit toggled; select the carry script,
enter carrying state (shared and local), and set timer to 40.

Shared encounter states are tested in order: gone, carrying, freed, released (`SnatcherCells`).
Gone returns idle. Carrying affects only the Mudman currently carrying: decrement the byte timer;
while nonzero, port 1 fire plus down selects release and transitions both shared and local state to
released; otherwise repeat carry. On expiry clear shared carry, set shared/local freed, mark the
first fighter dead, and fall into freed. Freed selects the swallow script, kills the target job,
and clears both freed flags only when the local freed flag is set. Released clears both release
flags, toggles target pause, clears target contact links, restarts the target job on its
`idle_script`, subtracts one HP from the Mudman, and selects hurt.

With none of those shared states active, an unseen Mudman decrements its byte timer. Zero returns
idle; any other result copies target `x`/`depth`, appears 75 pixels to its right facing 3 when
`target.x < 160` (signed), otherwise 75 to its left facing 1. Choose appear and enter shown +
grab-ready state. Grab-ready tests depth and inclusive `x` distance `20..80`: toggle target pause,
mark it dead, choose the sink script, and set shared gone. Otherwise clear grab-ready and choose
emerge.

Normal approach uses §10.20's approach helper. With its flag set and near clear, walk; with near
set recompute absolute `x` distance. Distances `<= 50` walk; `< 75` choose strike and set shown +
grab-ready; `< 100` choose reach only if depth is near; all other cases walk.

Walking advances phase through block 0 (`+1`, §10.20); right/left reads the bounded 4-phase
`x`-step table decoded from `mog`, and up/down uses `-2`/`+2`. Apply the movement probe, clear
blocked components, add wrapped word coordinates, and select the phase's walk script; if both
components are zero, reset phase and select idle. No arena clipping is applied. Shared snatch
state belongs to the fight and its replay snapshot, initialized to zero per encounter. The
appearance script also invokes decoded sound pickers (§10.32); the handler itself draws no random
numbers.

### 10.26 Flyer

Single-target handler for type `0x00` (`sim/fight_ai/flyer.py`). All tunables, four step words,
and fixed scripts are decoded at runtime from `mog`.

The target is the first fighter. Every call starts with idle as next script, input cleared, and
action set to `0x20` (heavy). An attacker whose type is not `0x00` takes priority: subtract its
contact damage with word wrapping, then use its action as a byte offset into this Flyer's hurt
table. Another Flyer is ignored, falling through to the hit branch. A hit on a non-Flyer selects
`after_hit_script` unless the victim has no hit target, has signed `hp <= 0`, and demo is off. In
that case kill the **first fighter's** job, mark the first fighter dead, end the fight, and choose
one of two fixed finishing scripts according to whether this Flyer and the hit victim share the
same facing byte. Hits on Flyers fall through to motion.

Motion compares `x` as a signed word. Facing 3 turns only at `x < 0`, places `x` at `-50`, and
sets facing 1. All other facings turn at `x >= 340`, place `x` at `380`, and set facing 3. A turn
XORs the shared alternation word with 1; nonzero copies the target's depth, zero adds
`(beam_word & 7) << 2` to it (word wrapping). Then draw the simulation PRNG exactly once: store
`(draw & 15) | 5` as a byte timer and decrement it once; a nonzero result returns idle (one idle
script turn, not a multi-frame wait). There is no random draw or lane update away from a turn.

Otherwise increment animation phase as a byte, resetting it to 0 when it equals 4. Index the walk
script at `phase * 4` and the step word at `phase * 2`. Negate the step when facing bit 1 is set,
add it to `x` with word wrapping, and return the selected walk script. No approach, movement probe,
or arena clipping is applied. Out-of-bounds phases raise cleanly.

**Deterministic beam surrogate:** `Fight.step(vbl)` supplies `beam_word = u16(vbl)` before the
handler pass so lane variation remains strictly deterministic at 50 Hz with no PRNG perturbation,
I/O, or rendering dependence (§7 / ADR-002).

The alternation word persists across encounters in `FightLoader`'s `FlyerCells` and participates
in both runtime snapshots and session hashes.

### 10.27 Troll stalker

Single-target handler for type `0x40` (`sim/fight_ai/stalker.py`). All operands, relocated
scripts, and bounded step tables are decoded at runtime from `mog`.

Each handler call clears input and defaults to idle; action is retained. A nonzero hit target
takes priority and selects `after_hit_script` without taking damage or spawning a spark. Otherwise
an attacker subtracts contact damage (§10.19, wrapped word), spawns a hit spark, and selects the
fixed hurt script. The invalid hurt table noted in §10.15 is never indexed. With neither link, a
first fighter with signed `hp <= 0` makes the Troll idle.

Otherwise run the approach helper (§10.20). Flag clear means attack; recompute absolute `x`
distance. Distances `< 100` or `>= 150` choose action 8 and the fixed strike script. In `[100, 150)`,
choose heavy action `0x20` and its fixed script, unless the previous action was already `0x20`, in
which case strike. Strike also writes the shared hop facing and relocated hop-table offset; heavy
does not alter those cells. No PRNG draws occur in the handler.

With the approach flag set, walk by block 0. Right has priority over left: read the `{dx, dy}`
word pair for the **current** phase (masked to `0..3`), negating `dx` for left. Up has priority
over down and replaces `dy` with `-5` or `+5`. Each selected directional helper sets the phase
increment to `+1` if input contains the actor's facing bit (right for facing 1, left otherwise),
or `-1` otherwise. Then apply §10.20's step helper (advance phase, apply movement probe, clear
blocked components, add wrapped coordinates, select walk script; all-zero input resets phase and
returns idle). There is no arena clipping.

**Hit spark** (shared by later creature handlers): ensure the idle-object type maps to the idle
handler, then spawn its fixed script with the effects frame list at `(hit_x, 0, hit_y)` and
`facing = first_fighter.facing` as an ordinary pool record and job.

The Troll's first-wave list is empty, so setup calls the alternating next-creature routine once
for the initial spawn while preserving the decoded concurrency cap of 2 for refills (§10.5, §10.6).

**Attack screen shake.** The heavy script triggers a VBL screen-shake effect with initial wait and
reload 3 and a decoded displacement table (`0xFFFF` ends the effect and restores the viewport;
other words carry signed high-byte vertical pixel offsets). Overlapping starts consolidate cleanly
into one active hook. The effect state and last VBL belong to fight snapshots and advance once per
VBL independently of rendering, offsetting the retained image within the 320×256 canvas without
shifting collision coordinates, sprites, stamps, or palette. The heavy script also calls a decoded
two-iteration random sound picker (§10.32).

### 10.28 Balok drake

Single-target handler for type `0x30` (`sim/fight_ai/drake.py`), using the shared trajectory and
hit-spark helpers (§10.23, §10.27). All thresholds, scripts, sounds, and table pointers are decoded
at runtime from `mog`.

Default next script is idle; input and action are not cleared on entry. Priorities: flying state,
attacker, hit target, grabbed state, recovery state, then normal decisions (`DrakeCells` with
explicit `DrakePhase`). An attacker subtracts contact damage, spawns the shared hit spark, and
selects fixed hurt. A heavy (`0x20`) hit toggles the victim's pause, selects grab, and enters
grabbed state. An action-8 hit selects after-strike; other hits select `after_hit_script`. Grabbed
selects carry and transitions to recovery. During recovery, first-fighter `hp <= 0` XORs the shared
finisher toggle with 1, chooses one of two finish scripts, and marks finished. Otherwise clear the
first fighter's links, toggle its pause, restart its idle job, move that job's `x` to Balok `x + 75`
(minus when facing bit 1 is set), reset state, and select after-hit.

Normal decision idles if target signed `hp <= 0`. Save target `x`/`depth` in shared words and face
it (`1` for signed `self.x < target.x`, else `3`). If depth is within `depth_reach`, clear phase
and inspect absolute `x` distance:
- `<= 70`: clear jump cooldown and go to jump aiming;
- `<= 80`: select action 8 / hop-strike (writing hop facing and table) unless previous action was 8,
  in which case heavy;
- `<= 120`: select action `0x20` / heavy;
- `<= 180` with the first fighter out of daggers: idle;
- all other distances or depth mismatch: go to aiming.

Aim uses §10.23's helper with an explicit reach offset of 80 (stored in `FlightAimState`). Aim
steps `<= 3` (signed) idles. Otherwise decrement a nonzero jump cooldown byte; if still nonzero,
idle. Clear action, cap **request** steps at 20 (signed), save that as remaining steps, retain the
uncapped aim-step and arc words, start the shared flight, enter flying state, and select
takeoff/landing.

In flight, clear jump cooldown, step the keyed trajectory (an absent slot keeps coordinates), then
decrement remaining steps regardless of trajectory completion. Zero lands normally. Otherwise
select flight; when `(aim_steps >> 1) >= remaining` (signed), `height >= -40`, and absolute `x`
distance `<= 10`, copy target `x`/`depth`, restart the target on the fixed victim-landing script,
mark the first fighter dead, and land. Landing sets jump cooldown to 5, zeroes height and phase,
and selects takeoff/landing; `arc < 8` emits the soft-landing sound, otherwise starts screen shake
and emits the heavy-landing sound pair. The handler draws no PRNG.

**Counter engine call:** decrements the owning actor's animation timer byte. Using the signed
pre-wrap subtraction, if negative it makes one simulation PRNG draw (discarded after low-byte
mask) and reloads the timer to the decoded constant 30.

Balok's single-entry next-creature list always spawns that fixed entry without flipping the
two-entry arena toggle, with a concurrency cap of 1. Shared `DrakeCells` persist across encounters
like `FlyerCells` and participate in snapshots and session hashes. The grab callback emits its
decoded sound pair (§10.32).

### 10.29 Guardian

Single-target handler for type `0x08` (`sim/fight_ai/guardian.py`), decoded at runtime from `mog`.
Type `0x08` uses a main actor and a reserved second body record. Setup places the main actor at
`(100, 5, 100)`, facing 1, with the creature frame list and wave count `1 / 1` (no standard wave
scaling). Reserve the body record immediately after the main record. Encounter state (`GuardianCells`
with explicit `GuardianPhase`) starts idle, with the target cell initialized to the first fighter
and refreshed only after hurt/hit checks.

On every handler entry select idle, clear input, and sync main `x`/`depth` into the body job if it
exists. Attacker wins over hit-target and staged phases: clear encounter state, subtract contact
damage, select fixed hurt, and if signed absolute `x` distance to the previous target is `<= 60`,
snap to `target.x + 60` facing 3 (or `- 60` otherwise), syncing body again. A hit-target sets the
cooldown byte (`+106` high byte) to 5, clears encounter state, syncs body, and keeps the current
job/script without clearing action.

Otherwise target the first fighter and handle staged grab/lunge phases in priority order:
- lunge follow-up and post-grab release scripts (when a grab is active, release sets hop facing
  from the main actor, toggles first-fighter pause, restarts the knight's released script, and
  clears the grab-active flag);
- grab-attempt phases at inclusive `x` distance `130..150` (far) or `120..140` (near), which
  toggle first-fighter pause, mark grab active, select the matching grab script, and write cooldown
  byte 5 or 4.
All staged exits sync body.

Ordinary decisions idle when target signed `hp <= 0`. Run §10.20's approach helper: when movement
is requested and depth is not near, walk immediately; when depth is near, recompute absolute `x`
distance. Decrement cooldown byte when nonzero; still nonzero walks. At distance:
- `<= 100`: choose heavy (`0x20`), heavy script, first hop table, cooldown 6 (no second body sync);
- `<= 130`: choose action 8, strike script, cooldown 6, and sync;
- `<= 140`: choose action 4, lunge script, second hop table, cooldown 5, and walk;
- farther: walk (fixed 5-pixel steps, right before left and up before down, word-wrapping, no
  clipping/probe, syncing body).

Guardian script callbacks:
- **Spawn body:** creates the body job on its decoded script using the main job's `x`, `height`,
  `depth`, facing, and frame list.
- **Sync/free body:** copies main job facing to body job, or frees the body job/record.
- **Grab damage:** subtracts decoded 10 HP from the first fighter and toggles its pause.
- **Throw/release:** toggles first-fighter pause and repositions its job (`facing = main.facing ^ 2`,
  `depth = main.depth`, `x = clamp(main.x ∓ 137, 1..319)`). Restarts idle when alive; otherwise
  requests the death fade targeting palette entries `2..7` to black and restarts the knight's death
  script.
- **Sound callbacks:** fixed 4-channel sound sequence and random sound-pair picker (§10.32).

Missing jobs are ignored safely. `GuardianCells` are encounter-owned and included in snapshots.
The hurt script branches on HP and ends the fight directly without ordinary wave decrement.

### 10.30 Dragon and linked objects

Single-target handlers for the dragon (type `0x14`) and its two linked arena objects (type `0x2C`,
`sim/fight_ai/dragon.py`), using shared helpers (§10.20, §10.23, §10.27). All tunables, fixed
scripts, table pointers, and sound IDs are decoded at runtime from `mog`.

**Setup:** uses persistent actor handle 5 (not a pool monster), initialized at `(80, -40, 100)`,
facing 1, creature frame list, cleared links/action/input/encounter state (`DragonCells`), starting
idle. Allocates two type-`0x2C` linked objects in order at `(5, 0, 80)` and `(5, 0, 120)` sharing
the dragon tables, with `1 / 1` wave counts and no wave scaling. The first knight uses its normal
entry script; pool and dragon jobs start paused until the entry script releases them.

**Main handler:** default next script is idle. Attacker precedes hit-target. A type-`0x0C` attacker
sets the damaged flag, subtracts contact damage, selects the hurt table by attacker action, and
spawns a hit spark at the dragon's contact coordinates. A dagger (`0x34`) sets the damaged flag,
selects hurt offset 12, subtracts 3, and spawns the spark. Other attackers keep the current script
if the dragon job is running; otherwise think normally on the dragon actor. On hit-target,
`action != 4` keeps the job; `action == 4` frees the target's job/record and selects the fixed
bite/finish script (which marks the first fighter dead). With no links, clear action before
thinking.

**Ground step** (also callable as a script callback): clears dragon input; if the post-breath flag
is set, saves `reach_x`/`too_close_x` and temporarily replaces them with `2`/`1`. Runs §10.20
approach against the first fighter, then forces facing 1. Applies right before left (`x + 5` if
signed result `< 100`, `x - 5` if signed result `> 30`) and up then down (5 pixels, word wrap).
When the post-breath flag was set, restores the saved `reach_x` and `too_close_x` onto the dragon
actor. Copies actor `x`/`depth` into its job.

After ground step, saves signed absolute `x` distance:
- `< 140`: if in near stance, pick an attack; otherwise start near flight.
- `>= 140`: if in far stance, pick an attack; otherwise start far flight.

**Start flight:** sets flying state and stance (near or far), resets phase, selects walk table
offset 32 (near) or 64 (far) first entry, sets actor cooldown word to 13 (near) or 9 (far), fills
the trajectory request owned by handle 5 from current coordinates to `x = 100`, first-fighter
depth, height `-70` (near) or `-30` (far), steps `13`/`9`, arc `80`/`120`, starts it, and syncs
links.

**Flight handler:** decrements cooldown word (clearing flying state at zero), tracks target depth
by `+5` when `depth < target.depth` else `-5`, steps the shared trajectory (accepting `x`/`height`
and keeping tracker depth), increments phase byte (clamped to 7 when `>= 8`), selects walk offset
`32` (near) or `64` (far) plus `phase * 4`, and syncs links. Hurt does not cancel flight.

**Attack pick:** clears post-breath flag. Target `hp <= 0` or approach `near == 0` idles. In far
stance, selects action 8 and fixed strike. In near stance, `distance <= 70` with damaged flag clear
selects action 4 / bite; otherwise selects action `0x20` / breath, sets post-breath flag, and
spawns an idle-object job (type `0x28`, creature frame list) at `(dragon.x + 55, 0, dragon.depth + 5)`,
facing 1, running the decoded fire script. Both near attacks clear the damaged flag.

**Linked records:** normal sync writes actor depth `dragon.y + link_offset` into link A and
`dragon.y + link_offset - link_gap` into link B. The job-sync callback updates both linked jobs and
actor records with those depths, safely ignoring missing jobs.

**Object handler (type `0x2C`):** defaults to idle, first target. Attacker returns idle; hit-target
returns idle (and unless target is type `0x14`, sets hop facing 1 and the ordinary hop table). With
neither link: dragon signed `hp <= 0` selects fixed object-death; else target `hp > 0`, depth
within object reach, and signed `target.x <= 100` selects action `0x14` (20) and fixed attack;
otherwise syncs linked records and idles.

**Callbacks:** fixed sound starts on channels 0 and 1, ground step, linked-job sync, random
two-draw sound picker, and channel-release callbacks (§10.32). Death comes from the hurt script's
HP branch and ends the fight directly.

### 10.31 Computer knight

Single-target handler for type `0x10` (`sim/fight_ai/computer_knight.py`). All distances, step
tables, overrides, and day-indexed odds bytes are decoded at runtime from `mog`.

The type-`0x10` handler clears input and defaults to idle. Its target is the opponent when it is
the first fighter, otherwise the first fighter. Attacker takes priority over hit target. Hurt
always uses the knight-versus-knight rule of §10.19 regardless of attacker type (block while alive,
contact damage without protection, hurt table; when already down select the fixed knight down-hard
script). On a landed hit, keep when target is in action `0x1C` and either target type is `0x0C` or
own action is `0x20`/`0x04`; otherwise use `after_hit_script`.

Normal thinking saves the previous action in `ComputerKnightCells.last_action`, then runs approach
(§10.20) against the selected target. Movement requested with depth not near walks immediately;
otherwise recompute absolute `x` distance when movement was requested, and decide. Own action is
not cleared on idle or walk.

A down target clears only the high cooldown byte (`+106`); at signed distance `> 90` walk, else
strike `0x08` unless the shared gloat latch is set (in which case idle). Against a living target,
with block latch clear, consume one percent draw. When its signed byte is at least the signed odds
byte and facings differ: opponent action `0x08` within signed `x` distance 120 selects defend
`0x10`; action `0x20` or `0x04` within 120 selects block `0x1C`. When the guard range check fails,
the true distance is preserved for subsequent attack selection.

Then consume a percent draw. A signed byte greater than odds attacks; otherwise consume one
discarded full draw, then walk. Attack tests in order: signed distance `<= 90` and
`last_action != 0x08` selects `0x08`; `<= 95` and `last_action != 0x20` selects `0x20`; `<= 100`
and (`daggers == 0` or `last_action != 0x04`) selects `0x04`; otherwise with daggers select `0x0C`,
else walk. Every selected action uses own action script table. Odds are indexed by the zero-based
day word, clamped to `0 .. len(odds) - 1` (nominal 20-byte decoded table).

Walking clears the block latch and uses §10.20 step helpers in up/down/right/left order with three
bounded 4-phase `{dx, dy}` step tables (`rules.steps`) and `-5`/`+5` vertical overrides. The old
phase (masked to `0..3`) supplies movement; phase advancement and probes follow §10.20 with no
arena clip or obstacle probe. Fight snapshots include day and `last_action`.

### 10.32 Fight sound requests and sound pickers

This subsection specifies every fight-script sound callback (§10.18) and how the simulation hands
sound requests to the audio layer (`app/synth.py`, §6.2).

**Sound request kinds.** Every fight audio event is appended in execution order (job pass, script
tick, and contact pass) as one of three request types:

- *play*: start a sequence on the next unreserved channel (also emitted by script opcode `0xA4` and
  handler sounds such as parry clang or Balok landing/grab pairs).
- *fixed*: mark channel `0..3` busy and start a sequence on that channel.
- *release*: clear a channel's busy bit (and upper bits `4..7`) with its decoded mask and play the
  decoded silence sequence (`0xA7`).

Channel allocation belongs to presentation (§6.2) and never feeds back into simulation state.

**Random draws.** Every random sound picker consumes full draws from the shared simulation PRNG
(`sim/rng.py`, §11.2) in exact execution order so replays remain deterministic.

**Picker families (decoded at runtime from `mog` by `assets/sound_rules.py`):**

- *Masked add:* one PRNG draw masked with a decoded bitmask, optional fold (value `0` stays `0`,
  nonzero decrements by `1` so `0` and `1` map to the same sound), plus a decoded base id. Includes
  both single-draw pickers and the Dragon's paired two-draw picker (one folded, one plain).
- *Plain cycle:* increments a session-persistent counter word (wrapping to `0` at a decoded limit)
  and adds a base id; consumes no PRNG draw.
- *List cycle:* each list-cycle callback owns its own decoded terminator-bounded (`0xFFFF`) word
  list and independent offset slot in `SoundCells.list_offsets`, stepping by 2 and wrapping to `0`
  at the terminator without affecting any other list; consumes no PRNG draw.
- *Fixed-channel start:* emits one or four fixed-channel requests (e.g. Dragon channel 0/1 starts,
  Guardian 4-channel fanfare).
- *Branching sound-pair picker:* one PRNG draw masked to `0..3`, selecting one of four decoded
  two-sound play pairs (Mudmen and Guardian variants).
- *Table lookup picker:* one PRNG draw masked to `0..3` indexing a decoded 4-byte table (sign-extended),
  or a counted multi-iteration loop drawing `0..7` per iteration from a decoded 8-byte table (Troll).
- *Modulo-4 gated sound:* increments a persistent counter word masked to `0..3` and emits one play
  id when the result is zero; consumes no PRNG draw.

All persistent picker counters and list offsets start from their decoded initial values and
participate in session snapshots.

## 11. Overworld and Turns

The overworld is one screen: the map picture with small sprites on it. Knights take turns. The
knight whose turn it is moves one pixel per frame under joystick (or computer) control until a
**move budget** is used up; a **proximity scan** lists what the knight is standing next to, and
the fire button acts on that list. There are no paths, no nodes to hop between and no random
encounters: a fight starts only from the node menu, from a computer knight's arrival, or from
the dragon's touch. `sim/` implements this section; `app/` draws it and feeds the input word.

Numeric parameters are decoded at runtime from the user's `mog` executable (§11.16); values in this
section document the standard overworld rules. Comparisons are signed 16-bit unless stated;
arithmetic wraps at 16 bits.

### 11.1 State

Besides the records of §9, the map keeps these cells (all words unless noted). In `sim/` they
are fields of one overworld state object.

| Cell | Meaning |
|---|---|
| `turn` | Index 0..3 of the knight record whose turn it is. |
| `current` | The record of that knight (also the active-fight block's `current`). |
| `spent`, `budget` | Move budget accounting (§11.6). |
| `move` | The move word of this frame, same bits as the actor's `input` (§9.2): 0 right, 1 left, 2 down, 3 up, 4 fire. |
| `terrain_counter`, `blocked` | Terrain slow-down (§11.6). |
| `travel`, `ambush`, `saved_x`, `saved_y` | Map modes (§11.9). |
| `arrivals` | Up to 10 rows `{key, kind}` built by the scan (§11.7). |
| `dragon_touch` | Up to four knights whose box touches the dragon. |
| `dragon_active`, `dragon_timer`, `dragon_speed_x`, `dragon_speed_y` | Dragon flight (§11.10). |
| `skipped` | Knights passed over in a row by the scheduler (§11.11). |
| `day`, `moon_index` | Clock (§11.12); `moon_frame` and `moon_subcount` live in the active-fight block (§9.6). |
| `region_code` | Region of the tile the current knight stands on (§11.5); the arena set-up reads it (§10.2). |
| `bad_luck` | Set by a failed gamble item, cleared after a fight (§10.7). |
| Computer-knight cells | Walk line, roam list and target, shop wish and town target (§11.13). |

Three more groups of words are written at every turn set-up but nothing reads them: the
quarter and three-quarter marks of the budget, and three latches. They are not modelled.

### 11.2 Random numbers

All overworld, gift, shop, combat, and sound-picker draws share one deterministic 32-bit shift-register
PRNG (`sim/rng.py`, `Rng`), preserving exact draw counts and ordering across replays:

- **State:** one 32-bit unsigned word.
- **Draw:** repeat eight times: let `t = ror32(state, 3) ^ state`; shift `state` right by one bit
  and insert bit 1 of `t` into bit 31. The updated 32-bit state is returned; callers mask the low
  bits they need.
- **Percent draw:** one draw, low 7 bits; values `>= 100` have 27 subtracted (range `0..100`).
- **Seed:** selected from four 32-bit seeds decoded from `mog` (indexed `0..3` from the replay
  seed, or injected directly in deterministic tests).

### 11.3 New game

In this order (the draws are consecutive):

1. Scheduler cells cleared: `skipped`, `bad_luck`, `spent`, `turn`, `day` are 0;
   `moon_frame = 45`, `moon_subcount = 0`.
2. All four knight records become **computer knights**: `kind = 4`, `type = $10`,
   `input_port = 4`, one of four fixed names, and map positions (15, 100), (300, 100),
   (160, 20), (160, 180) for records 0..3.
3. The dragon (record 4) gets one life, its creature initialisation, `type = $14`, facing 1,
   `kind = 5`, and its hoard: four item rolls and one gold roll (§12) into its inventory.
4. The market stock is cleared and filled by six item rolls; the count of slot `$08` then gets
   2 added (§12).
5. The 24 lairs and their loot inventories are cleared; each lair's `loot` is linked and
   its `gold` cleared.
6. **Keys.** The lairs form four groups of six (records 0..5, 6..11, 12..17, 18..23). One index
   0..5 is drawn (low 3 bits of a draw, redrawn while above 5). The lair at that index in group
   0 gets key mask 8, in group 1 mask 4, in group 2 mask 2, in group 3 mask 1.
7. **Loot.** For each lair in order: a percent draw is compared against a four-band table in
   `mog` (`{limit, kind}` pairs; the first band whose limit is not below the roll). Kind 1 is
   one gold roll, kind 2 three item rolls, kind 3 one gold roll and two item rolls (§12).
8. **Lair definitions** from four parallel 24-entry tables in `mog`: a long whose high word is
   `handler_offset` and whose low word is the initial `creatures_left`; the map position
   (`x`, `y` words); `param14` (word); `param16` (long).

Knight selection (§12 owns the screen) then gives the first `player_count` records a human
`kind` 0..3. A human knight gets its name and starting position by kind: kind 0 at (10, 10),
kind 1 at (300, 5), kind 2 at (26, 180), kind 3 at (300, 185). All four records then get their
inventory, the record defaults of §9.2 and the knight fight tables, and `tile_x = map_x >> 3`,
`tile_y = map_y >> 3`.

The map scene set-up that follows frees all jobs, stops the map colour jobs, sets up the turn
(§11.11), recalculates all four knights' derived values (§9.3) and clears the key state.

### 11.4 The map screen and its frame

One map frame lasts **2 VBLs** (a fight frame lasts 6, §10.7).

**Screen entry** (at the start of the game and after every menu action, place, fight, status
sheet or turn change):

1. Clear the key state.
2. Build the background: the map picture, then the lair markers (§11.15), then the other
   knights. Copy it to both screens.
3. Set up the turn (§11.11). This recomputes `budget` but leaves `spent` alone.
4. Clear `move = 0` and run the move step (§11.5) to refresh `tile` and the proximity scan without moving.
5. Draw the current knight and run the map jobs (the dragon), flip.
6. Start the map colours if they are not running: fade to the map palette, one colour ramp and
   one colour cycle (§11.15). Then, if the dragon is not active, try to spawn it (§11.10). The
   entry palette fade blocks before human map input is polled, so keys, movement and fire are
   ignored while the map fades in.

**Each frame**, in this order:

1. Stamp the frame start.
2. **Decide the move word.**
   - Human knight: run the terrain test (§11.6); if not blocked, read the joystick, else the
     word is 0.
   - Computer knight (`kind == 4`): the decision chain of §11.13, the terrain test,
     `spent += 1`, and if not blocked one step of the walk line.
3. **Charge the step** (human only): outside travel and ambush mode, if the word has any of
   the four direction bits, `spent += 1`. The charge is made before clipping, so pushing
   against the map edge costs budget; a frame blocked by terrain costs nothing.
4. **Keys.** For a human knight: space opens the status sheet (sheet 9, §12; the map colours
   are stopped first and the screen is re-entered afterwards); `E` sets `spent = budget`, which
   ends the turn. For any knight: `Q` leaves for the farewell screen and the title.
5. **Fire.** If the word has the fire bit: in ambush mode the map modes are cleared first; then
   the node menu runs (§11.8). A non-zero result re-enters the screen.
6. **Dragon.** If the dragon attacks the current knight (§11.10), the map colours stop and the
   dragon encounter runs.
7. **Budget.** If `spent < budget`: run the move step, draw the current knight and the map
   jobs, flip, restore the background on the hidden screen, wait for the frame time, next
   frame. Otherwise run the turn scheduler (§11.11): it either re-enters the screen for the
   next knight or ends the game.

### 11.5 Move step, clipping, tile

The move step does nothing to the position when the move word is zero. Otherwise:

1. **Clip** the word against the position before the step: at `x <= 0` clear left, at
   `x >= 310` clear right, at `y <= 0` clear up, at `y >= 190` clear down. The clipped word is
   written back.
2. **Step** one pixel per remaining direction bit: right `x + 1`, left `x - 1`, up `y - 1`,
   down `y + 1`. Opposite bits cancel. A diagonal moves one pixel on both axes for one unit of
   budget.

Then, always: recompute the tile and run the proximity scan (§11.7).

**Tile.** With `w`, `h` the size of frame 0 of the map sprite set (§11.15):
`tile_x = clamp((s16(map_x) + (w >> 1)) >> 3, 0, 39)`,
`tile_y = clamp((s16(map_y) + h) >> 3, 0, 24)`. The tile is the 8 x 8 cell under the middle of the
sprite's bottom edge, clamped to the 40 x 25 map grid. The **tile index** is
`tile_y * 40 + tile_x` (`0..999`), indexing two 1,000-byte tables of `mog` data, one byte per cell
of the 40 x 25 grid:

- the **terrain mask** table (§11.6);
- the **region** table: the region code (0, 4, 8, `$C`; §10.2) of the cell. It is read into
  `region_code` at every turn set-up, so a fight uses the region of the tile the knight stood
  on when the turn was last set up (screen entry, or the prologue of a place visit).

### 11.6 Terrain and the move budget

**Terrain test** (once per frame, before the move word is decided): `blocked` is cleared. In
travel or ambush mode nothing else happens. Otherwise the tile is recomputed and the mask byte
of its cell is read; a mask of 0 leaves the knight free. For a non-zero mask,
`terrain_counter += 1` and the frame is blocked when `terrain_counter & mask` (mask
sign-extended to a word) is non-zero. A mask of 1 lets every second frame through, a mask of 3
every fourth. The counter is never reset.

**Budget.** `budget = derived_endurance << 4` (§9.3), set by the turn set-up. With the starting
values that is 96 units. A human turn ends when `spent >= budget`; each walking frame costs one
unit, standing still costs nothing, and a turn has no time limit. A computer knight pays one
unit per frame whatever it does. Places, fights and items end a turn by setting
`spent = budget` (§10.7, §12).


### 11.7 Proximity scan

Run after every move step for the current knight at `(cx, cy)`. It rebuilds the arrival list
and draws a highlight sprite over everything it lists.

**Box test.** Two boxes touch when their x intervals and their y intervals both pass this
test: with A = `[a0, a1]` and B = `[b0, b1]`, they pass when `b0 < a1` and `b1 >= a0` (B
starting exactly at A's far edge does not count, B ending exactly at A's near edge does). An
interval runs from the position to the position plus the width (or height) of a frame of the
map sprite set.

**Order.** All ten rows of the arrival list are cleared, then rows are appended:

1. **Places** (skipped in travel mode): each map node (§9.5) in table order. A = the node at
   its position with the size of the frame whose number is the node id; B = the knight with
   the size of frame 0. A home village (`$15`..`$18`) counts only for the knight of kind
   0..3 respectively. A hit draws frame `id` at the node and appends
   `{key = x << 16 | y, kind = id}`.
2. **Other knights** (skipped in travel mode): records 0..3 except the current one, in
   order. A = the current knight, B = the other, both with frame 0's size. A hit draws the
   other knight's highlight (frame `kind + 5`, or frame `$2A` when it has no lives) and appends
   `{record, 1}`, or `{record, $21}` when it has no lives.
3. **Dragon touch** (skipped in travel mode): the touch list is cleared; if the dragon is
   active, each of the four knights (the current one included) whose box touches the dragon's
   is put on the touch list and highlighted. A = the dragon with frame `$14`'s size at its
   `x - 10`, `y`; B = the knight with frame 0's size. The dragon keeps its map position in the
   fight fields `x` and `y` (§9.2), not in `map_x` / `map_y`.
4. **Lairs** (also in travel mode): each of the 24 lairs with `map_x >= 0`. A = the lair with
   frame 31's size, B = the knight. A hit draws frame 31 at the lair and appends `{lair, 2}`.

A row whose key is zero ends the list.

### 11.8 Node menu and dispatch

Fire on the map runs the menu routine on the arrival list:

- **No row:** nothing happens, result 0.
- **One row:** it is dispatched at once.
- **Travel mode:** scan the arrival list until the first zero key; dispatch the first row of
  kind 2 (a lair), or return 0 if none precedes the zero key.
- **Otherwise the menu:** the key state is cleared and a panel is drawn at (50, 100): frame
  `$20` of the map sprite set as the panel, the knight's own frame (`kind`) at (55, 105), the
  headline (the knight's name followed by the " may ..." string) at (65, 105), then one line
  per row starting at y = 115 and 6 pixels apart at x = 55: the digit `1`, `2`, ..., a space,
  and the row text. The text is the lair string for kind 2, the battle string plus the other
  knight's name for kind 1, and for a place the entry `kind - $15` of a 14-entry string table.
  All strings come from `mog` (§11.16). The menu then waits for a key `1`..`9` whose row
  exists; other keys are ignored. There is no way to leave the menu without choosing.

**Dispatch by the row's kind:**

| Kind | Action |
|---|---|
| 1 or `$21` | Knight meets knight (§10.1, §12) with the current knight and the row's record. |
| 2 | Lair entry with the row's lair (below). |
| anything else | Place visit with the kind as the place id (§12). |

The action's result goes back to the frame; non-zero re-enters the map screen.

**Lair entry.** Without travel mode: the creature fight for the lair's `handler_offset`
(§10.3). A lost fight shows the temple sheet and returns. A won fight gives `progress + 1` and
shows the loot sheet (sheet 2, §12). In travel mode there is no fight: the loot sheet opens
directly, but only to look (nothing can be taken there, §12.5). After the loot sheet the lair is tidied (§11.9) and, in travel mode, the knight is
put back on the saved position and the modes are cleared.

### 11.9 Lair visibility and map modes

**Visibility.** A lair is on the map while its `map_x` is not negative. After a lair's loot
sheet (not in travel mode) the lair is hidden, both coordinates set to -1, when its `gold`
word is zero and all 24 bytes of its loot inventory are zero. A lair that still holds loot
stays visible and can be entered again; `creatures_left` (§10.7) says how many creatures the
next fight has. Hidden lairs are skipped by drawing and by the scan; the computer knights'
roam list gives them the largest distance (§11.13).

**Modes.** Two flags change how the current knight moves. Both are cleared at every turn end.

| Mode | Set by | Effect |
|---|---|---|
| **Travel** | The position-mark item (§9.4 slot `$02`): flag set, position saved | Terrain never blocks, walking costs no budget, the scan lists only lairs, fire shows the loot of the first listed lair without a fight and without taking anything (§12.5), and afterwards the knight is back on the saved position. Drawn with frame `kind + 10`. |
| **Ambush** | A good roll of the teleport item (slot `$0C`): flag set, position saved | Terrain never blocks and walking costs no budget. Fire clears the modes before the menu runs, so the knight walks anywhere for free and then acts normally from there. Drawn with frame `kind + 15`. |

A bad roll of the teleport item instead moves the knight to a random spot:
`map_x = (draw & $FF) + 32`, `map_y = (draw & $7F) + 36`, x drawn first.

### 11.10 The dragon

**Spawn.** Tried at every map screen entry while `dragon_active` is 0. It happens when
`day >= 2` and the dragon's `lives` byte is not negative (a slain dragon has `lives = $FF`).
On spawn: all jobs are freed; the dragon record gets `x = 10`, `height = 0`, `y = 100`,
facing 3, `type = $28`, `anim_phase = 0`; its frame list is the map sprite set in all five
slots; a job starts with the first of the 16 flight scripts; `dragon_speed_x = 2`,
`dragon_timer = 100`, `dragon_active = 1`. Then a target is drawn: the low 2 bits of a draw
pick a record 0..3, redrawn (up to a bounded retry limit) until that knight has lives; if no
knight is alive, no target is set. The target goes into the
dragon's `engaged_with`. `dragon_speed_y` is 1.

**Flight** (the type `$28` handler, once per map frame while the map jobs run):

1. `dragon_timer -= 1`; below zero it restarts at 100.
2. While the timer is 60 or less the dragon **hovers**: `x += dragon_speed_x`, the hover
   script plays, nothing else changes (no edge test).
3. Otherwise it **flies**: `x += dragon_speed_x`. If the target's `map_y` differs from the
   dragon's `y`, `y` moves by `dragon_speed_y` towards it. If `x > 350`: `x = 345`, bit 1 of
   `facing` flips, the x speed negates. If `x <= -20`: `x = -10`, flip, negate. `y > 200`
   becomes 0, `y < 0` becomes 200. `anim_phase` advances modulo 16 and selects the flight
   script.

With no target the target `map_y` reads as 0.

**Attack.** Tested every frame (§11.4 step 6): the dragon's `lives` is not negative, it is
active, its `engaged_with` is the current knight, and the current knight is on the touch list.
Then the dragon encounter runs:

- a computer knight loses one life and loses the encounter at once;
- a knight that is frogged or has no lives loses at once;
- otherwise the dragon fight (§10.1) decides.

A lost encounter transfers loot to the dragon (§9.4 transfer order). A won fight marks the
dragon slain (`lives = $FF`), gives the progress award and shows the hoard sheet (§12). Either
way `spent = budget`.

`dragon_active` is cleared by the arena reset that precedes every fight and by the prologue of
every place visit (§12). The next screen entry then spawns the dragon again at its start
position with a newly drawn target.

### 11.11 Turn scheduler

**Turn set-up** (every screen entry, every place visit, and inside the scheduler) for record
`turn`: `input_port = 2`; `type = $0C` unless `kind == 4`; `budget = derived_endurance << 4`;
`current` and the active-fight block's `current` take the record; the encounter kind is
cleared; the tile is recomputed and `region_code` read (§11.5).

**Turn change** (when `spent >= budget`): `skipped = 0`, then repeat this pass until it says
play or game over:

1. Clear the map modes (§11.9).
2. `turn = (turn + 1) & 3`, `spent = 0`.
3. If `turn` wrapped to 0, a **round** is over: run the clock (§11.12), then show the
   "Next Day" screen.
4. Turn set-up for the new record. Its `engaged_with` is cleared, and the computer-knight
   cells for the town target, the walk line and the roam list are reset.
5. Decide:
   - `frog_days > 0` (signed byte): the knight is passed over; next pass.
   - `lives > 0` (signed byte): **play**; the map screen is entered for this knight.
   - `kind == 4`: a dead computer knight is passed over; next pass.
   - otherwise (a human knight out of lives): `skipped += 1`; if `skipped == player_count`
     the game is **over** (farewell screen, then the title), else next pass.

A frogged knight does not count towards `skipped`. With every human frogged and no computer
knight able to play, the passes run through rounds (each with its "Next Day" screen) until a
curse runs out.

### 11.12 Clock, moon and the "Next Day" screen

The clock runs once per round (four turns), in this order:

1. `moon_subcount += 1`. If it is now above 3: `moon_subcount = 0`, `day += 1`,
   `moon_index = (moon_index + 1) & 7`, the **day turnover** runs, and `moon_frame` takes the
   entry `moon_index` of the 8-byte moon table (§9.6).
2. The **overnight** rule of §9.3 runs for all five records (curse and recency decay, then
   regeneration).

So the "Next Day" screen appears after every round and knights heal every round, while the
counter called `day` here (the one the dragon's spawn tests) and the moon step once per four
rounds. `moon_index` starts at 0 and `moon_frame` at 45; the cycle of eight moon steps takes
32 rounds, and the dragon first appears after 8 rounds.

**Day turnover**, for records 0..3 in order:

- A computer knight (`kind == 4`): `recency = $FF`; if it has lives, a negative `gold` is
  reset to 0 and it receives the wizard's gift roll (§12) as if it had visited him. Because its
  `recency` is `$FF`, the curse outcome is rerolled, so the gift is always an item, a stat
  point or gold.
- Any knight whose `life_loss` is non-zero loses one life.

**"Next Day" screen:** the map colours are stopped (fade out); the `ch.piv` picture is shown
with the "Next Day" text from `mog` and the moon as frame `moon_frame` of `ki.cel` at
(119, 12); the game waits for a fire press and release; the palette goes to black.

The palette faded in (36-tick fade-to) is the shared "last picture" palette. Decoding a picture
writes its palette words into that buffer, but `ch.piv` has 4 planes and writes only words
0..15. So the screen shows `ch.piv`'s own colours 0..15 (the night sky and trees) over the map
picture's colours 16..31, which the moon cel and the bold text use. Showing the whole map
palette instead would display orange trees on olive green.

### 11.13 Computer-controlled knights

A knight of `kind == 4` runs this chain every frame of its turn, in this order. Every draw
named here happens whether or not its result is used.

1. **Roam list** (once per turn): for each of the 24 lairs, the Manhattan distance from the
   knight (`|dx| + |dy|` on map positions, 16-bit), or `0xFFFF` for a hidden lair. The list is
   sorted cleanly by `(hidden_flag, distance, index)` so visible lairs come first in ascending
   distance order (ties broken by ascending lair index) and hidden lairs come last.
2. **Roam target** (every frame): the low 2 bits of a draw, redrawn while zero, pick row 1, 2
   or 3 of the list (the second to fourth nearest). That lair is the roam target; a flag
   records whether it is hidden.
3. **Stat purchase:** with at least 3 `progress` points the knight buys one point of a picked
   stat (the stat pick and its draws are specified in §12).
4. **Rest item:** if `lives <= 3`, or `hp` is below a quarter of `hp_max`, and the knight owns
   a piece of slot `$00`: one is used and its rest effect applies (§9.4).
5. **Opponent:** the other three knights are sorted by Manhattan distance, nearest first
   (stable). If the knight has no `engaged_with` yet, those three neighbors are tried in order. A
   candidate that is itself a computer knight is skipped without a draw. If the roam target
   is hidden the first candidate is engaged at once; otherwise one draw decides: low 7 bits
   of 25 or less engage, anything else moves on. Computer knights never pick each other;
   knights out of lives are not excluded.
6. **Scroll of Acquisition:** with an opponent engaged and a count in slot `$0E`, one piece is
   used, the good jingle plays and the meeting is settled without a
   fight, the opponent as the loser (§9.4 transfer order).
7. **Speed item:** with a count in slot `$0A`, an opponent engaged, and that opponent at a
   Manhattan distance of at least `derived_endurance << 4`: the jingle plays, one piece is
   used and `budget` doubles.
8. **Shop wish** (the town target is cleared first). No wish with `gold <= 10`. Otherwise the
   first of these that applies (clearing `wish.item = 0` for non-item wishes):
   - a life (cost 25, `item = 0`) when `gold > 25` and `lives <= 2`;
   - armour, best first, at the smith's prices (battle 75, plate 50, mail 30): the first one
     the gold pays for decides. It is wanted if the worn armour is worse (battle: if the worn
     one is not exactly battle armour); if it is not wanted, the armour step ends without a
     wish;
   - a sword: with gold for the claymore (25) and a worn sword below claymore (`< 24`, including
     the broad sword), set cost 25, kind sword and item claymore (`24`) and return immediately;
     otherwise with gold for the broad sword (10) and a worn sword below broad sword (`< 23`),
     set cost 10, kind sword and item broad sword (`23`);
   - daggers (cost 2, `item = 0`) when it carries 5 or fewer.

   When a wish stands, the **town target** is chosen: from the knight's tile, the Manhattan
   distances to tiles (12, 7) and (37, 20); the second town if strictly nearer, with walk
   target (297, 157), else the first with (94, 47).
9. **Arrival**, tested against the arrival list of the last scan (at most its first seven
   rows):
   - With a town target: when a row of kind `$19` or `$1A` is listed, the turn ends
     (`spent = budget`), the purchase is made and the target cleared. Nothing else is tested
     while a town target is set.
   - Else with an opponent engaged: if it is not listed, nothing more happens this frame. If
     it is listed, the knights meet (§10.1) and the turn ends.
   - Then (also with no opponent): if the roam target lair is listed, the turn ends. The
     computer knight does not enter the lair.
10. Terrain test (§11.6), `spent += 1`, and if not blocked one step of the **walk line**.

Steps 5 to 8 are skipped while a gate word is set; in the original nothing sets it, so they
always run.

**Walk line.** Set up on the first walk step of a turn towards, in this priority: the engaged
opponent's map position, the town target, the roam target lair's position. With `dx`, `dy` the
differences target minus knight: the x bit is right for `dx >= 0`, else left; the y bit is
down for `dy >= 0`, else up; the major axis is y when `|dy| > |dx|`, else x; the error starts
at the major length. Each step moves along the major axis and subtracts the minor length from
the error; when the error goes negative the major length is added back and the step also
moves along the minor axis. The line is not recomputed during the turn, even if the target
moves or changes, and the walker does not stop at the target: it keeps stepping until the
budget runs out, an arrival ends the turn, or the map edge clips it. Standing exactly on the
target it keeps stepping along x.

**Purchase** (on arrival in town): `gold -= cost`, then by kind: a sword or an armour replaces
the worn one (armour also recalculates `hp_max` and derived endurance); a life sets
`hp = hp_max` and `lives += 1`; daggers run the loop below.

Dagger loop: add one dagger (paid for by the initial `gold -= cost`), stop once `daggers >= 10`
(the decoded `dagger_cap`) or `gold < dagger_price`, otherwise deduct `dagger_price` from `gold`
(`u16(gold - dagger_price)`) and repeat.

A human knight's turn has none of this: the joystick word is the only input.

### 11.14 Order of draws on the map

For a deterministic replay the draws must happen in exactly this order. Per frame of a
computer knight's turn: the roam target (one or more draws), the stat purchase (only when it
has the points), the opponent draws (zero to three), then whatever the arrival triggers (a
meeting draws, a purchase does not). Per screen entry: the dragon's target draws, only when it
spawns. Per round: the wizard's gift rolls of the day turnover, only on a day change, for
records 0..3 in order. A human knight's frame draws nothing by itself.

### 11.15 Drawing

- **Picture:** the map is picture 8 of `test` (§3.1), shown with its own palette.
- **Sprites:** all map sprites are frames of `mi.c` (§3.2), drawn top-left at the given map
  position. The node panel text uses the small font.
- **Background layer** (rebuilt at screen entry): a marker, frame `$14`, at every visible
  lair; then every knight except the current one at its map position: frame `kind` (0..4),
  frame `kind + $2B` when frogged and alive, frame `$21` when out of lives.
- **Per frame:** the current knight with frame `kind + 5`, plus 5 in travel mode, plus 10 in
  ambush mode; the highlights the scan drew (§11.7); the dragon through its job's script.
- **Colour jobs:** a ramp with parameters (`$1F`, `$FF`, step 1) and a cycle over entries
  `$15..$17` (step 1, period `$18`). They run while the map is shown and are freed, with a
  fade out, before any other screen (§11.18).

Frame numbers used: 0..4 knights, 5..9 current or highlighted knight, 10..14 travel, 15..19
ambush, `$14` (20) lair marker and dragon box, `$15`..`$1E` place highlights, 31 lair
highlight, `$20` menu panel, `$21` dead knight, `$2A` dead knight highlighted, `$2B`..`$2F`
frogged knights. Frame `$14` falls in the ambush range for kind 4; a computer knight never
enters ambush mode, so the two uses do not meet.

### 11.16 Reading the map data from `mog`

Read as data by offset (found through the relocations of the code that loads them, §10.15):
the map node table, the terrain mask and region tables (1000 bytes each), the four lair
definition tables, the lair loot odds table, the moon table, the PRNG seed table, the 16
dragon flight scripts and the hover script, the menu strings and the 14 place names, the
"Next Day" text, the computer knights' names.

Read as code operands with the instruction word checked (§10.15): the knights' starting
positions, the smith prices the computer knight shops with, the town tiles and walk targets,
the stat price, the dragon's spawn day.

Rule constants that describe the screen or an algorithm stay in code: the clip limits, the
frame time, the menu layout, the masks and thresholds of the draws.

### 11.17 Notes and conflicts

- Map keyboard shortcuts compare translated characters (`E` end turn, `Q` quit/farewell, Space
  status sheet, digits `1`..`9` node menu selection) via the key translation table decoded from
  `mog` (§11.18).
- The computer knight's scroll rule (§11.13 step 6) reads slot `0x0E` (exchange/acquisition scroll,
  §12.6) and takes loot from the engaged opponent without a fight.
- Each knight plays once per **round**, the "Next Day" screen follows every round, and the day
  counter and moon phase step every fourth round.

---

### 11.18 Map implementation boundary and palette jobs

`OverworldState` (`sim/overworld.py`) uses the pixel map directly: `Actor.map_x/map_y` and
`tile_x/tile_y` are authoritative, and the map and `Fight` share the same `Rng` instance and
persistent `Actor` records. Without decoded map data, headless title/menu/fight tests may construct
a session, while entering or stepping the map reports missing disk assets cleanly.

`assets/map_data.py` decodes map nodes, 1,000-byte terrain and region tables, the four PRNG seeds,
default actor fields, human and computer knight starting positions and names, lair definitions,
menu strings, and the keyboard translation table (mapping raw keycodes for Space, `E`, `Q`, and
digits `1`..`9`) from `mog`. Sprite dimensions come from `mi.c` (47 frames, `0..46`; an out-of-range
frame request raises cleanly). `Small.font` contains 72 variable-width glyphs indexed through a
decoded character map (`(ch - 32) & 0xFF`), advancing by each glyph's width.

The map colour ramp targets palette index 31 toward `0x00FF` (period 1, infinite ping-pong between
saved colour and target); the colour cycle rotates entries `21..23` right by one every 24 VBLs.
Fade, ramp, and cycle state advance in simulation/host updates, never during render calls.

Arrival rows retain raw keys (`1..4` for knights, `>= 6` for lairs, packed `(x, y)` for places).
All ten arrival rows are cleared on each scan; out-of-bounds table reads raise cleanly. Travel mode
skips places, knights, and dragon touches while leaving the previous touch list intact. Menu digits
select rows directly and freeze map movement until a valid digit arrives.

### 11.19 Scheduler, clock and map-dragon integration

The turn scheduler (`sim/turns.py`) visits all four persistent records in record order, including
computer knights (`turn_order` maps record indices to human selection order followed by computer
knights). A scheduler step clears `skipped` once, then advances records until play, farewell, or a
round boundary. At a round boundary it runs upkeep once (day turnover before overnight) and
suspends until the Next Day screen receives release/press/release.

**Overnight & transfers:** recency subtraction clamps at 0 (recency `0xFF` skips recency and frog
decay); nonzero `frog_days` decrements by 1; regeneration runs only when `s16(hp) < s16(hp_max)`,
adding `(u16(hp_max - hp) >> 2) | 1` and clamping to `hp_max` (above-max HP clamps directly without
wraparound). Computer daily gifts share §12.9/§12.12 rules and gift state. Rejection-sampling loops
are bounded at 4,096 retries. Gold halving uses integer floor division (`gold // 2`). Zero lives
transfers all inventory slots (resetting `loser.sword = 22` when slot 4 moves); nonzero lives
transfers one owned slot. A dragon winner (type 20) halves gold once up front and does not halve a
second time when no items move. Derived stats are recalculated for the four knights after transfer.

`assets/turn_data.py` decodes moon frames, Next Day linked text lists (14-byte records rendered in
`bold.f` with narrow `width - 3` advance and centred span), moon coordinates, dragon spawn day,
dragon flight scripts (16 scripts) and hover script, timer/speed/edge bounds, and vertical speed.
Spawning the map dragon runs a real script job on `mi.c` starting at the dragon actor's initialized
position `(actor.x, actor.height, actor.y)`, selecting flight/hover scripts through the type-`0x28`
handler (`sim/map_dragon.py`).

Dragon targeting samples the four knight slots via the shared `Rng` until a living knight is found
(bounded). Dragon attacks test the previous scan's touch list after menu/key processing and before
budget/movement: computer knights lose a life immediately, frogged/dead humans lose without a
fight, and healthy humans enter the Dragon fight. Loss transfers loot to the persistent dragon; a
won fight sets `dragon.lives = 0xFF`, awards decoded progress, and opens the hoard sheet (§12.40).
`spent` is set to `budget` in all cases.

### 11.20 Computer map integration

`sim/ai_map.py` and `sim/ai_shop.py` implement §11.13–§11.14 on 2-VBL map frames. Mutable AI cells
(sorted lair rows, chosen lair and hidden flag, neighbor distances/handles, gate, town
distances/target, shop wish cost/kind/item, and Bresenham walk line) belong to campaign state and
participate in replay hashes. The scheduler clears town target, roam-built, walk-initialized, and
engaged handle at each new turn.

Roam sorting orders lairs by `(hidden_flag, distance, index)` with 4,096-draw retry bounds.
Shopping compares signed gold and equipment codes, sets `wish.item` explicitly for sword upgrades,
clears `wish.item = 0` for non-item wishes, and buys daggers until `daggers >= dagger_cap` (10) or
`gold < dagger_price`. Rest items clear `life_loss`, restore HP, and increment lives (capped at 5)
when already at full health. Acquisition transfers loot via §9.4 order and recalculates knight
derived values without ending the turn.

Arrival checks up to seven rows of the previous scan (stopping at the first empty key); a town
target suppresses opponent and lair checks. When a meeting duel runs mid-turn, the AI frame
suspends at arrival and resumes only its remaining terrain/charge/walk/budget tail on return
without repeating random decisions. `assets/ai_map_rules.py` decodes all AI prices, equipment IDs,
caps, town tiles/targets, engagement odds, rest thresholds, and stat price from `mog` into frozen
records at runtime.

### 11.21 Bottom-edge map grid bounds

A legal bottom-edge position such as `(305, 190)` or `(310, 190)` with frame-0
height `10` produces a raw tile row of `25`, just past the 40x25 grid. Keep only
the nominal 1,000-byte (40x25) terrain and region arrays in `MapRules` and clamp
`tile_x` to `0..39` and `tile_y` to `0..24` inside `OverworldState.tile()`.
`OverworldState.grid_byte()` indexes only the 1,000-byte grid so lookups stay
within bounds without loading trailing bytes past the tables.

## 12. Places and Sheets

Everything that is neither the map (§11) nor a fight (§10) is one of two kinds of screen:

- a **sheet**: the knight's status panel with icons for stats, equipment and items, optionally
  beside a second panel (another knight, a lair's loot, the market stock, the smith's offer).
  One loop and one click handler serve all sheets; the sheet number selects the second panel
  and which clicks do something;
- a **picture screen**: a backdrop with a few buttons or a short animation (the two towns, the
  healer, the mystic, the dice house, the wizard, the Stonehenge ritual, text messages).

Texts, prices, odds tables, and layouts are decoded at runtime from the user's `mog` executable
(§12.22); numeric values in this section document the standard rules. `sim/` holds the rules and
sheet state; `app/` draws and feeds the pointer.

### 12.1 Sheet numbers

| No. | Sheet | Second panel | Opened by |
|---|---|---|---|
| 1 | Meeting | The other knight | After a knight fight, or a meeting without one (§12.18) |
| 2 | Lair loot | The lair's loot and gold | A won lair fight, or a look into a lair in travel mode (§11.8) |
| 3 | Offer | none (wide layout) | Stonehenge without the right moonstone (§12.16) |
| 5 | Smith | The smith's fixed offer | Town button |
| 6 | Market | The market stock | Town button (Highwood) |
| 8 | Acquisition | Another knight, selectable | Using the Scroll of Acquisition |
| 9 | Status / temple | none (wide layout) | Space on the map or in Highwood, home village, after a lost fight, after the wizard, after Stonehenge |
| 10 | Dragon hoard | The dragon's inventory and gold | A won dragon fight |
| 11 | Wyrm | Another knight, selectable | Using the Scroll of the Wyrm |

### 12.2 The sheet loop

**Open** with a sheet number: the change counter and the done flag are cleared, the screen
fades out, the pointer is switched on, the button text tables are built (§12.4), the sheet is
drawn (below).

**Loop**, until the done flag is set: hit-test the pointer against the region list. A region
under the pointer has its text line shown. If a region is under the pointer and the pointer is
not locked, the click handler runs (§12.5). Then flip and redraw the moving parts.

**Pointer.** A hardware-sprite pointer moved by the joystick of the knight the sheet belongs
to, 2 pixels per VBL, clamped to x 0..314 and y 0..195. It is "locked" except while fire is
held, so a click is: fire down while over a region. There is no debounce in the loop itself;
every handler that changes something redraws the sheet, which takes long enough to act as one.
Opening does not move the pointer: the sheet reuses the caller's shared cursor cells, so a
sheet opened from a town button starts where that button was pressed. The open and close
fades block, so no pointer movement or fire is polled while a palette fade runs. Without
this, a press held across the open would immediately hit whatever lies under the pointer.

**Close:** fade out, pointer off. If the hand-over flag is set (sheet 11), the dragon's
`engaged_with` takes the knight shown in the second panel and the flag is cleared.

**Draw** (also after every change):

1. Clear the region list. Draw the panel frames from a fixed draw list (§12.3); the frame
   piece with number `$1A` also registers the **done** region at its position (25 x 117).
2. Pick the two knights of the sheet and fill the two button arrays (§12.4).
3. Left panel: the sheet's knight (§12.3), with the "use" array. Sheets 9 and 3 use the wide
   layout: everything shifted right by 74 pixels, one panel only.
4. Right panel, shifted by 150 pixels, with the "take" array:
   - sheet 2: the lair's loot (§12.8);
   - sheet 1: if the other knight has no lives the change counter is cleared; if the change
     counter is non-zero the sheet number becomes 9 and drawing starts again (so one take from
     a living knight ends the meeting, a dead knight can be emptied); else the other knight's
     panel;
   - sheet 11, and sheet 8 while nothing has changed: the other knight's panel and the
     **next knight** button (frame `$2C` at (146, 71), 20 x 20);
   - sheet 8 after a change: the change counter is cleared, the sheet number returns to the
     sheet the scroll was used from, drawing starts again;
   - sheet 5: the smith's icons; sheet 6: the market stock as an inventory; sheet 10: the
     dragon's inventory and gold.
5. Set the four colours of the panels: two for the sheet's knight and, on sheets 1, 8 and 11,
   two for the other knight, by `kind` (the class colour pairs come from `mog`, §12.22).
6. Flip and show.

### 12.3 Panel layout

All icons are frames of `ki.cel` (§3.2); positions are for the left panel before any shift.
Every icon drawn through the icon routine also registers a region of the icon's size carrying
`{button index, type, mask, field}` (§12.4).

**Knight panel** (derived values are recalculated first, §9.3):

| Element | Frame | Position | Step | Count | Button | Type | Field |
|---|---|---|---|---|---|---|---|
| Name (text) | – | (60, 24) | – | – | – | – | – |
| Strength row | `$26` | (41, 35) | 0 | `strength` | 0 | 3 | `$46` |
| Constitution row | `$27` | (41, 42) | 0 | `constitution` | 2 | 3 | `$47` |
| Endurance row | `$28` | (41, 49) | 0 | `endurance` | 1 | 3 | `$48` |
| Gold icon | `$2A` | (89, 42) | 0 | 1 | 4 | 2 | `$4A` |
| Stat bars (draw list) | `$29`, `$2A`, `$2B` | (89, 35), (89, 42), (89, 49) | – | – | – | – | – |
| Numbers: strength, constitution, endurance | – | x 63, y 35 / 42 / 49 | – | – | – | – | – |
| Numbers: progress, gold | – | (112, 35), (112, 42) | – | – | – | – | – |
| "hp/max" text | – | (112, 49) | – | – | – | – | – |
| Lives | `$11` (second panel `$12`), +2 while frogged | (41, 59) | 19 | `lives` (a byte with bit 7 set shows 5) | 3 | 3 | `$49` |
| Daggers | `$15` | (38, 78) | 10 | `daggers` | 5 | 3 | `$4C` |
| Sword | the sword code (capped at `$19`) | (43, 95) | – | 1 | 10 + (code - `$16`) | 2 | `$58` |
| Armour | the armour code | (29, 112) | – | 1 | 6 + (code - `$1B`) | 2 | `$5C` |

A stat row with step 0 draws all its icons on one spot; the number beside it carries the value.

**Inventory icons** (same routine for a knight, a lair's loot, the market stock, the hoard):

| Slot (§12.6) | Frame | Position | Step | Shown at most | Button | Type |
|---|---|---|---|---|---|---|
| `$02` | 9 | (87, 164) | 16 | 4 | 19 | 5 |
| `$06` | 3 | (33, 149) | 12 | 3 | 20 | 1 |
| `$08` | `$0A` | (69, 133) | 20 | 4 | 21 | 1 |
| `$14` keys, bits 0..3 | 5, 6, 7, 8 | x 76, 94, 112, 130, y 111 | – | 1 each | 17 | 1, mask = the bit |
| `$16` moonstones, bits 0..3 | 2, 1, 0, 0 | from (103, 111) | 16 | 1 each | 14, 15, 16, 14 | 1, mask = the bit |
| `$00` | 4 | (31, 165) | 13 | 4 | 18 | 5 |
| `$0A`..`$12` (five scrolls) | `$0B`..`$0F` | columns from x 30, 25 apart, y 183 | – | 2 each (the second as frame `$10`, 4 right) | 22..26 | 5 |

Moonstone icons advance by an explicit 16-pixel horizontal step, independent of earlier rows.

**Lair loot panel** (sheet 2): three decoration frames (`$1F` at (58, 46), `$20` at (76, 33),
`$21` at (58, 60)); if the lair's gold word is non-zero, the gold icon `$25` at (87, 64)
(button 4, type 2, field `$4A`) with the text "*n* gp." at (92, 91); the sword-of-sharpness
icon `$19` at (43, 95) when slot `$04` is non-zero (button 13, type 1, field 4); then the
inventory icons of the loot. The **hoard** (sheet 10) is the same without the decoration,
using the dragon's inventory and `gold`. The **market** panel is the stock's inventory icons
plus the sword-of-sharpness icon.

**Smith panel** (sheet 5): mail `$1C` at (23, 145), plate `$1D` at (64, 145), battle armour
`$1E` at (106, 144), type `$A` with masks 1, 2, 4, field `$5C`; broad sword `$17` at
(50, 107) and claymore `$18` at (47, 125), type `$A`, masks 1 and 2, field `$58`; thirteen
dagger icons `$15` from (32, 89), 9 apart, type `$A`, field `$4C`.

### 12.4 Regions and button text tables

A **region** is a rectangle with: the button cell it belongs to, an id long (7 marks the done
region), a word whose low nibble is the **type** and whose next nibble is the **mask**, and a
**field** word (an inventory slot offset `$00`..`$16`, or an actor field offset: `$46`..`$48`
stats, `$49` lives, `$4A` gold, `$4C` daggers, `$58` sword, `$5C` armour).

A **button cell** holds a text and a flags word. There are two arrays of 27 cells, "use" for
the left panel and "take" for the right one; a region's button index selects the cell. Index
order: 0 strength, 1 endurance, 2 constitution, 3 lives, 4 gold, 5 daggers, 6..9 the four
armours, 10..13 the four swords, 14..16 moonstones, 17 key, 18..26 the items in the order of
§12.6.

Seven text tables of 27 entries exist; the sheet number picks one per array:

| Table | Texts | Array and sheets | Flags |
|---|---|---|---|
| Plain | names only | default for both arrays | `$03` |
| Temple | names; "drink" / "use" / "cast" wording for items | use, sheet 9 | `$13` |
| Offer | blank except moonstones, key and "offer ..." for items | use, sheet 3 | `$13` |
| Sell | "sell ..." | use, sheet 6 | `$13` |
| Take | "take ..." | take, sheets 1, 8, 10, and 2 unless in travel mode | `$23` |
| Buy | "buy ..." | take, sheets 5 and 6 | `$23` |
| Stat | "increase ..." for the three stats | see below | – |

Bit 4 (`$10`) of the flags means "may be used", bit 5 (`$20`) "may be taken", bit 6 (`$40`)
"stat may be bought".

**Stat buttons.** After the use array is filled, if the sheet's knight has at least 3
`progress` points, each of the first three use cells whose stat is not exactly 5 gets the
"increase" text and has bit 6 toggled.

### 12.5 Click dispatch

1. The **done** region sets the done flag.
2. The **next knight** button advances the second panel to the next of the four knights that
   is not the sheet's knight (a counter stepping modulo 4), and redraws.
3. Otherwise by region type, with the flags of the region's button cell:

| Type | Action |
|---|---|
| 5 | On sheet 6: the market click (§12.11). Else, without flag bit 4: the take action if flag bit 5 is set, else nothing. With bit 4: **use the item** (§12.7). |
| 1 | On sheet 6: the market click. Else the **take** action if flag bit 5 is set (§12.8). |
| 3 | With flag bit 6: **buy the stat** of the field (§12.9), redraw. Then, with flag bit 5 and field `$4C`: the dagger top-up (§12.8). |
| `$A` | The smith click (§12.10). |
| `$C` | **Give up** one piece of the field's slot (§12.16), redraw. |
| other | With flag bit 5, by field: `$4A` take gold, `$5C` take armour, `$58` take sword (§12.8); redraw. |

On sheet 3 every icon drawn through the sheet-aware routine has its type forced to `$C`; the
keys and moonstones are drawn through the plain routine and keep type 1, so they cannot be
offered.

Consequences that the implementation must reproduce: items can be **used** only on sheet 9
(the only sheet whose use array has bit 4); things can be **taken** only from the right panel
of sheets 1, 2, 8 and 10; in travel mode sheet 2 shows the loot with the plain table, so
nothing can be taken (the Gem of Seeing only looks).

### 12.6 Items

All item display names are decoded at runtime from the text tables in `mog` (`assets/sheet_data.py`).
Each inventory slot (`§9.4`) serves one fixed functional role:

| Slot | Functional role | Kind |
|---|---|---|
| `0x00` | Rest / healing potion | used (rest) |
| `0x02` | Map lair-inspection gem | used (travel mode, §11.9) |
| `0x04` | High-tier sharp sword | worn while held |
| `0x06` | Max-HP protection ring | passive (`+20` `hp_max` each) |
| `0x08` | Damage-halving talisman | passive (halves incoming damage per piece, §10.11) |
| `0x0A` | Move-budget haste scroll | used (gamble on move budget) |
| `0x0C` | Teleport / ambush scroll | used (ambush mode or random spot, §11.9) |
| `0x0E` | Exchange / acquisition scroll | used (sheet 8) |
| `0x10` | Dragon-targeting scroll | used (sheet 11: redirects dragon target) |
| `0x12` | Duel-avoidance protection scroll | used when challenged (§12.18) |
| `0x14` | Valley keys | four flag bits (`0..3`) |
| `0x16` | Moonstones | four flag bits (`0..3`) |

Moonstone display labels map bits `0..2` to the three decoded lunar-phase texts (bit 3 shares bit
0's label and bit 2's icon).

### 12.7 Using an item

The count of the slot drops by one (unchecked) and the slot is remembered as the **last item
used** (the callers of §12.16 and §12.18 read it). Then by slot:

| Slot | Effect |
|---|---|
| `$00` | **Rest:** `life_loss` cleared; if `hp == hp_max` the knight gains a life (a result of 6 or more becomes 5); `hp = hp_max`. Click sound. |
| `$0A` | Percent draw. Above 10: good jingle, `budget` doubled. Else: bad jingle, `bad_luck = 1`, `budget` halved. |
| `$0E` | Good jingle; the current sheet number is remembered, the second panel starts at the first other knight, and sheet 8 opens in place of this one. |
| `$02` | Good jingle; travel mode on with the position saved (§11.9); the sheet ends. |
| `$0C` | Percent draw. Above 15: good jingle, ambush mode on; else bad jingle and the random spot (§11.9). The sheet ends either way. |
| `$10` | Good jingle; the hand-over flag is set, the second panel starts at the first other knight, and sheet 11 opens in place of this one. |
| `$12` | Percent draw. Above 10: the sheet ends, good jingle. Else: the sheet ends, bad jingle, `bad_luck = 1`, bad jingle again. |
| others | Only the decrement. |

The draw is made only for slots `$0A`, `$0C` and `$12`. The sheet is redrawn unless another
sheet opened. On sheet 8 the player takes one thing from the shown knight with the take
actions; the sheet then returns to the one the scroll was used from. On sheet 11 nothing can
be taken; the knight shown when the sheet is closed becomes the dragon's target.

### 12.8 Taking

Each successful take adds one to the change counter and redraws.

**Take an item** (type 1 or 5 region of the right panel, click sound first):

- Keys and moonstones: the whole mask byte moves (OR into mine, source cleared).
- Slot `$04`: the source loses one; my `sword = $19`; except on sheet 2, my count gains one
  and the other knight's `sword` falls back to `$16`.
- Any other slot: one piece moves. For slot `$06` my `hp += 20` first.
- Then my `hp_max` and derived endurance are recalculated.

No check is made that the source holds a piece; counts wrap in the byte (the sheet only shows
regions for what is there).

**Take gold** (field `$4A`): if `s16(gold) >= s16(gold_cap)`, return immediately without taking
more. Otherwise gold moves from the source (the other knight's `gold`, or on sheet 2 the lair's
gold word) until the source is empty or `gold` reaches `gold_cap`. A coin sound plays when the
source ran empty.

**Take armour** (field `$5C`): if my armour code is lower than the other's, I take it and the
other falls back to `$1B` (27). Hit points adjust cleanly by the armour HP bonus delta consistent
with `recalc_hp()` (`{28: 10, 29: 20, 30: 30}`): the taker gains `bonus(new) - bonus(old)` and
the loser drops `bonus(old)` (clamped at 0).

**Take sword** (field `$58`): if my sword is `$19`: the other's slot `$04` loses one, and
except on sheet 2 my slot `$04` gains one and the other's sword becomes `$16`; then derived
values are recalculated. Otherwise, if my sword code is lower than the other's, the two codes
swap.

**Dagger top-up** (type 3, field `$4C`, flag bit 5): daggers move one at a time from the
other knight until I have exactly 10 or the other has none.

### 12.9 Buying a stat

With flag bit 6 on the clicked stat row: the stat byte of the field gains one; constitution
also gives `hp += 10`; `progress -= 3`; derived values are recalculated. The price (3) is a
word in `mog`. Because of the stat-button rule (§12.4) a stat at exactly 5 cannot be bought,
one above 5 can.

**Stat pick** (used by the wizard, the mystic, the valley and the computer knights): if all
three stats are 5 or more, no stat is picked. Otherwise: one draw, low 4 bits, a value above
8 has 7 subtracted; the result 0..8 indexes a nine-row table in `mog` that names a stat per
row (the original order is strength, endurance, constitution, endurance, strength, endurance,
constitution, constitution, strength); redraw while the picked stat is exactly 5.

The computer knight's purchase (§11.13 step 3): with at least 3 `progress`, a stat pick; if a
stat was picked it gains one and `progress -= 3`. No recalculation is done there.

### 12.10 The smith (sheet 5)

Fixed prices, read from `mog`; a purchase needs `gold >= price` (signed).

- **Armour** (the lowest set mask bit): mail 30, plate 50, battle armour 75. The armour is
  replaced without comparing with the worn one (a cheaper one replaces a better one); `hp`
  gains 10 / 20 / 30; `hp_max` is recalculated.
- **Sword:** broad sword 10, claymore 25; refused when the worn sword's code is the same or
  higher.
- **Dagger:** 2 gold each while the knight carries fewer than 10.

### 12.11 The market (sheet 6)

The stock is an inventory filled at the start of the game (§11.3) and changed only by trade.
The price list has one word per slot (index = slot / 2), set up from `mog` when the text
tables are built. The pointer's x decides: at x >= 160 (the stock panel) a click **buys**,
left of it a click **sells**.

- **Buy:** refused when the price exceeds the gold. Else `gold -= price`; keys and moonstones
  move by mask (OR into the knight, XOR out of the stock) with no recalculation; any other
  slot moves one piece; slot `$06` gives `hp += 20` and recalculates `hp_max`. Other counted
  slots do not recalculate the knight's derived values on purchase. The buy sound plays before
  the price test.
- **Sell:** the piece (or mask) moves to the stock; `gold += price >> 1`, then gold above 150
  is cut to 150; selling slot `$04` puts the knight's sword back to `$16`; `hp_max` is
  recalculated. Then redraw and the sell sound.

### 12.12 Gift rolls

Three routines fill inventories at random; the new game (§11.3), the wizard and the valley
use them.

- **Gold roll:** one draw, low 5 bits; above 21 subtract 10; add 10. The result 10..31 is
  added to the knight's `gold` (no cap) or to a lair's gold word.
- **Item roll** into a target inventory: a percent draw is matched against a ten-band table in
  `mog` (limits 25, 35, 45, 55, 65, 75, 80, 85, 94, 100 for slots `$00`, `$02`, `$04`, `$06`,
  `$08`, `$0A`, `$0E`, `$0C`, `$10`, `$12`). The roll is repeated when the slot equals the
  previous gift (one shared memory, initially none), or when it is slot `$04` and the target
  already holds one. The memory is updated before the second test (so a refused sword also
  blocks a sword on the next try). The slot's count gains one. When the target is a knight's
  own inventory, slot `$04` sets `sword = $19` and slot `$06` gives `hp += 20` and a
  recalculation.
- **Wizard's gift:** one percent draw plus the knight's `recency` (byte addition, wrapping):
  up to 30 an item roll into the knight's inventory; up to 70 a stat point by the stat pick
  (no stat pickable: the whole gift is rolled again; constitution recalculates `hp_max` and
  then adds 10 `hp`; endurance recalculates derived endurance); up to 90 a gold roll; above
  that the frog curse, `frog_days = 3`, except that a knight with `recency == $FF` rolls the
  whole gift again. Which of several message variants is shown cycles per kind (four item
  messages, three gold messages).

### 12.13 The visit: prologue, classification, exits

Choosing a place in the node menu (§11.8) runs, before anything else: map colours off (fade
out), turn set-up (§11.11), the arena reset (all jobs and fight objects freed, fighter script
tables rebuilt, fade out, key state cleared), and `dragon_active = 0`.

| Id | Place | Section |
|---|---|---|
| `$15`..`$18` | Home village | §12.14 |
| `$19` | Highwood | §12.15 |
| `$1A` | Waterdeep | §12.15 |
| `$1B` | Stonehenge | §12.16 |
| `$1C` | Valley of the Gods | §12.17 |
| `$1E` | The wizard's tower | §12.20 |
| other | Nothing happens; the id is returned | – |

**Exits.** Three shared tails, each falling into the next:

1. **Temple exit:** sheet 9, then
2. **Spent exit:** `spent = budget` (the turn is over), then
3. **Set-up exit:** the map scene set-up of §11.3 (jobs freed, colours stopped, turn set-up,
   all knights recalculated, keys cleared) and a non-zero result, which re-enters the map
   screen.

### 12.14 Home village

The knight gains a life if it has fewer than 3 (signed byte). Then the temple exit: the status
sheet, where progress can be spent and items used, and the turn ends.

### 12.15 The towns

**Loading:** the loading-text screen is shown with the town's text; the town picture
(`HighWood.PIV` or `WaterDeep.PIV`, §12.22) is loaded with its palette.

**Screen:** the pointer starts at (290, 100) in Highwood and (30, 100) in Waterdeep. Five
button regions 64 wide are registered, ids 1..5 from top to bottom:

| | x | y of buttons 1..5 | Heights |
|---|---|---|---|
| Highwood | 256 | 30, 66, 106, 140, 183 | 16, 16, 16, 26, 12 |
| Waterdeep | 0 | 26, 63, 101, 134, 182 | 16, 16, 16, 31, 12 |

The picture fades in. The loop then polls: if the pointer is over a button and fire is
pressed, the button's action runs and the screen is drawn again; otherwise the keyboard is
read.

| Id | Highwood | Waterdeep |
|---|---|---|
| 1 | Smith (sheet 5) | Smith (sheet 5) |
| 2 | Dice house (§12.21) | Dice house |
| 3 | Healer (§12.19) | Healer |
| 4 | Market (sheet 6) | Mythral the mystic (§12.19) |
| 5 | Exit: pointer off, spent exit | Exit |

**Space key:** in both Highwood and Waterdeep, Space opens the status sheet (sheet `9`, decoded
from Highwood's status sheet load).

A town visit always ends the turn (the only way out is the exit button).

### 12.16 Stonehenge

**Match test.** With the knight's moonstone mask and the current `moon_frame`: bit 2 or bit 3
with frame 46, bit 1 with frame 45, bit 0 with frame 49.

**No match: the offer.** A recoloured message screen with the offer text; wait for fire; fade
out. The last-item memory is set to "none" and sheet 3 opens. There every item icon is a
give-up region: clicking one drops one piece of that slot (slot `$04` also puts the sword
back to `$16`), records the slot as the last item, recalculates and ends the sheet. If an
item was given: the **ritual screen** plays (below) and the knight is blessed: one life more
unless it has exactly 5, `hp_max` recalculated, `hp = hp_max`, `life_loss` cleared. Then fade
out and the temple exit.

**Ritual screen:** all jobs freed; the recoloured message screen with the ritual text;
`Hen1.p` loaded with its palette, `Hen1.c` as the cel set, the `he.a` sound bank; two jobs
(type `$28`) run the two ritual scripts at (160, 0, 100); the knight's four class shades are
written into the palette from entry 8 on; three sounds start; the palette fades towards the
picture's with period 4. The loop runs the jobs every 6 VBLs until the first script calls the
type handler, which ends the screen; fade.

**Match: the ending.** The **ending code** is built: bit 0 for frame 46, bit 2 for frame 45,
bit 1 for frame 49; bit 3 for knight kind 3, bit 4 for kind 0, bit 5 for kind 1, bit 6 for
kind 2; bit 7 is always added. The quest-complete message is shown, 20 frames pass, fire is
awaited, and the game hands over to the `program` executable with the code (§12.23). It does
not return.

### 12.17 The Valley of the Gods

Without all four keys (`$0F`): a message, wait for fire, and the set-up exit; the turn is
**kept**.

With them: turn set-up, the guardian arena (§10.3), the fight.

- **Lost:** turn set-up; a stat pick, then two lives are lost and the picked stat drops by
  one unless it is 1 (if no stat is pickable, no stat is lowered). Then the temple exit.
- **Won:** `progress += 3`, the keys are taken away; a recoloured message; wait for fire, then
  10 frames; key state cleared, turn set-up, and a **moonstone**: the bit numbered by the low
  2 bits of a draw is set in the knight's moonstone mask. The map screen is always re-entered
  afterwards, and the turn is kept.

### 12.18 Knight meets knight

Started from the node menu on another knight, or by a computer knight's arrival (§11.13), with
a first knight (the one whose turn it is) and a second.

1. Map colours off. The pair becomes `current` and `opponent` of the active-fight block.
2. If the second knight is frogged or has no lives, there is no fight: continue at step 6 with
   the first knight as the winner.
3. **Scroll of Protection.** If the second knight is human and holds one: a message screen
   naming it, wait for fire; then sheet 9 opens **for the second knight** (it becomes
   `current` for the length of the sheet). If the last item used there is slot `$12`: with
   `bad_luck` clear the fight is avoided and the map returns; with `bad_luck` set the fight
   goes ahead.
4. Two computer knights never fight: back to the map.
5. **Fight** (§10.1, duel arena). Both lost: a human first knight sees sheet 9; back to the
   map. If the first lost, the pair is swapped so that the winner is first.
6. **Settlement.** A computer winner gets `progress + 1` and the loot transfer of §9.4, and
   the map returns. A human winner gets sheet 1 with the loser in the second panel; the pair
   is swapped back afterwards.

### 12.19 Donation screen, healer and mystic

Both screens load their picture (`HEA.piv` / `MYS.piv`) and the cel set `mys.cel`, put the
pointer at (160, 170), show a greeting text, start four synth voices and wait for fire. Then
the **donation screen**:

- the knight's gold becomes the **purse**, the donation starts at 0;
- drawn: the portrait (frame 0 mystic, 1 healer) at (2, 162) and (270, 162); button frames 4
  ("-") at (144, 169) and 5 ("+") at (162, 169), 3 (accept) at (131, 185), 2 (leave) at
  (173, 185); the purse at (20, 175) and the donation at (288, 175) with their labels;
- regions: "-" 14 x 8, "+" 14 x 8, accept 20 x 8, leave 32 x 8;
- "+" moves one gold from purse to donation, "-" one back, each followed by a redraw and a
  2-frame wait; **leave** clears both amounts and returns; **accept** writes the purse back
  as the knight's `gold` and returns.

**Leave** never touches the knight's `gold`; **accept** pays the donation whatever the service
then gives.

**Healer.** Not accepted: the refusal text. Accepted with a donation of 0: the "nothing given"
text. Otherwise, while at least 10 remains of the donation: clear `life_loss` if set; if
`hp != hp_max`, set `hp = hp_max` for 10 and go round again; else, unless `lives` is exactly
5, add a life for 15 and go round again; else stop. (The life step does not test that 15
remain; the donation word may go negative, which ends the loop.) Whatever remains of the
donation is lost. The reply text depends on whether less than 10 was given and whether a
curse was lifted.

**Mystic.** No donation: the "nothing given" text. Not accepted: the refusal text. Otherwise
the gamble: a stat pick (§12.9), then a percent draw plus a bonus by donation size (up to 9
gold +20, up to 19 +10, up to 29 0, up to 39 -10, up to 49 -20, up to 250 -30; table in
`mog`; donations above the last table entry use bonus 0). A sum of 50 or more
**wins**: the picked stat gains one (constitution also `hp += 10`), derived values are
recalculated; with no stat pickable the "nothing to raise" text. Otherwise it **loses**: a
stat of 1 stays ("unchanged" text); else it drops by one (constitution also `hp -= 10`, not
below 1) and derived values are recalculated. Larger donations lower the odds; the original
table is kept as it is.

Both screens end with the reply shown, a 50-frame wait, wait for fire, fade.

### 12.20 The wizard's tower

1. `WI2.P` and `WI1.P` are loaded with their palettes and the cel set `Wi1.C` (§12.22); the
   knight's five class shades are written into the palette from entry 6 on.
2. **Arrival:** a job (type `$28`, at (160, 0, 100)) runs the tower script; the greeting is
   printed at (150, 5); four synth voices start; the palette fades in; the loop runs every 5
   VBLs until fire.
3. **Gift:** the wizard's gift is rolled (§12.12). The second picture is shown with the gift
   text at (50, 130) and two jobs running the gift scripts; loop every 6 VBLs until fire.
4. **Farewell:** the first picture again with a speech chosen by the kind of gift (item, stat,
   gold, curse, or an omen text otherwise); loop every 4 VBLs until fire.
5. `recency = 70`. Fade out.

Then sheet 9 and the spent exit: the visit uses up the turn. A recent visit shifts the next
gift roll towards gold and the curse, and `recency` falls by 10 per round (§9.3).

### 12.21 The dice house

Not entered with `gold <= 0`. `tav.piv` is the room, `dice.piv` the table shown for a roll,
`dice.cel` the dice and the thrower. Regions: five bet buttons at x 268, y 38, 66, 94, 121,
147 (43 x 24) for bets of 1..5 gold, and a leave button at (268, 181) (45 x 16). The knight's
five class shades go into the palette from entry 6 on; three sounds start.

**Round:** leave at once if `gold <= 0`. Show the room, the gold at (282, 14), and start the
thrower's job (type `$44`) on its idle script. Its handler, once per job frame:

- fire not pressed, or pressed over nothing: stay idle;
- fire over a bet button: if the bet exceeds the gold, stay idle; else `gold -= bet` and the
  throw script starts;
- fire over leave: the screen ends;
- when the throw script ends: the roll.

**Roll:** three dice, each the low 3 bits of a draw, redrawn while above 5. They are drawn on
the table picture as frames of `dice.cel` at (115, 15), (49, 38), (75, 88) in the order
rolled, then sorted ascending and looked up in the payout table in `mog`: rows of three dice
values and a multiplier (the original has eleven rows with multipliers 4, 5, 6, 8, 10, 12,
14, 16, 18, 20, 30). A listed combination pays `bet * multiplier` into `gold` (no cap) with
the winning text; any other loses the stake. After 20 frames and a fire press the next round
starts.

### 12.22 Reading the place data from `mog`

Read as data by offset (through the relocations of the code that uses them, §10.15): all
texts (button texts, item names, greetings, replies, messages, speeches), the file name
strings of the pictures and cel sets (which is also how the exact spelling and case of
`HighWood.PIV`, `WaterDeep.PIV`, `HEA.piv`, `MYS.piv`, `mys.cel`, `tav.piv`, `dice.piv`,
`dice.cel`, `Hen1.p`, `Hen1.c`, `he.a`, `WI1.P`, `WI2.P`, `Wi1.C` is confirmed), the item
band table, the lair loot odds, the stat row table, the mystic's bonus table, the dice payout
table, the panel draw lists, the scripts of the dice thrower, the ritual and the wizard, the
loading-text cycle.

Read as code operands with the instruction word checked (§10.15): the smith's prices, the
market price list, the stat price, the healer's prices and caps, the gold cap, the village
life cap, the wizard's roll limits, the class colour pairs and shades, the town button
layouts.

Rule constants that stay in code: region types and flag bits, the icon positions of §12.3, and
the order of tests in every rule.

### 12.23 Ending, farewell and message screens

- **Message screen:** `message.piv` with a list of text lines from `mog`, in the picture's
  palette. The **recoloured** variant overwrites palette entries 1..6 with a dark red ramp.
  The **loading-text** variant shows the next of 14 texts in a cycle before fights (§10.2).
  Towns use the separate fixed welcome list with a substituted town name (§12.33).
- **Farewell** (quit key, or no human knight left, §11.11): the farewell text on a message
  screen; wait for a fire press and release; map colours off; back to the title.
- **Ending:** Stonehenge with the right moonstone stores the ending code (§12.16) where
  `program` reads its start flags and starts `program` again; with bit 7 set, `program` plays
  the ending sequence with `vmusic.cmp` (§7.4), choosing the moon and knight colours from the
  other bits (§12.39).

### 12.24 Corrections to earlier sections

- **§9.5, lair `occupied` (+8):** the word is the lair's **gold**. Gold rolls at the start of
  the game add to it, the loot sheet's gold icon shows and empties it, and the lair stays on
  the map while it or the loot inventory is non-zero (§11.9).
- **§9.4 names:** given by §12.6. Slot `$0E` is the Scroll of Acquisition and slot `$10` the
  Scroll of the Wyrm; "opens the exchange sheet 8 / hand-over sheet 11" described their
  mechanics correctly.
- **§9.6, moonstone pairing:** the damage rule (§10.11) pairs bits 0 and 3 with frame 46, bit
  1 with frame 45 and bit 2 with frame 49. Stonehenge (§12.16) pairs bits **2** and 3 with
  frame 46, bit 1 with frame 45 and bit **0** with frame 49. The two rules differ on bits 0
  and 2 in the original; both are kept as they are.
- **§11.8 / §11.9, travel mode:** entering a lair in travel mode opens the loot sheet with
  the plain table, so the Gem of Seeing shows a lair's contents and nothing can be taken.
- **§11.13 step 6 and §11.17:** the scroll the computer knight uses against an engaged
  opponent is the Scroll of Acquisition (slot `$0E`); there is no conflict with §9.4.
- **§10.1:** "temple sheet" and "status sheet" are the same sheet 9.

### 12.25 Sheet data initialization

The seven button text tables (27 cells each: `stat`, `temple`, `take`, `buy`, `offer`, `sell`,
`plain`) are decoded at runtime from `mog` by `assets/sheet_data.py` via the bounded table-init
reader (`assets/mog_code.py`). Each populated cell yields a decoded ASCII string from hunk 4; an
unwritten cell stays `None`, while an explicit pointer to `""` remains `""`, preserving sparse
smith and stat tables.

`assets/sheet_data.py` also decodes the narrow and wide panel draw lists (sequences of
`(frame, x, y, orientation)` tuples terminated by a negative frame word), the 32-word base sheet
palette, and the five knight class colour pairs (each pair substitutes into palette entries
`28..29` for the primary knight and `30..31` for a second knight).

### 12.26 Shared sheet implementation boundary

`app` owns decoded cels, palette, and immutable sheet rules; `sim/sheets.py` and
`sim/sheet_actions.py` own sheet number, owner/opponent handles, pointer position, last item,
change counter, done/hand-over flags, and ordered icon, text, and hit-region lists. Opening and
every action rebuild those lists and recalculate displayed actors; rendering is strictly read-only.
Joystick movement is 2 pixels per PAL tick within §12.2 bounds, and held fire dispatches each tick
while over a live region.

The common status scene hosts all sheets (`9` status/temple, `2` lair loot, `1` meeting, `3`
Stonehenge offer, `5` smith, `6` market, `8` acquisition, `10` dragon hoard, `11` dragon target).
`assets/sheet_data.py` also decodes the gold cap, gamble thresholds, and rest caps from `mog`
(stat price comes from `assets/ai_map_rules.py`). Out-of-range sprite or button accesses raise
cleanly.

### 12.27 Runtime town screen data

`assets/town_data.py` decodes Highwood and Waterdeep screen metadata from `mog` into frozen
records in `sim/town_types.py`:
- Five button rectangles per town (`x`, `y`, `width`, `height`, `id = 1..5`, `type`, `field`),
  contained strictly within the `320×200` playfield;
- Initial pointer coordinates and pointer cel filename (`po.cel`);
- Town picture filenames (`HighWood.PIV`, `WaterDeep.PIV`) and town name strings;
- Status sheet number (`9`) opened by the Space key in both towns.

Button action dispatch follows §12.15.

### 12.28 Town presenter and host continuations

Towns share the VBL joystick pointer of §12.2 (`sim/town.py`). Active buttons are polled before
Space; held fire over a rectangle (right and bottom edges excluded) dispatches its button id.
Child screens (sheets, healer, mystic, dice house) suspend town polling and restore the town
pointer to its decoded start on return without re-running visit setup or spending the turn.

The pointer cursor loads frame `0` of the decoded pointer cel (`po.cel`). Its two stored bitplanes
produce values `0..3` where `0` is transparent and `1..3` address palette entries `17..19`;
software composition adds `16` to nonzero pointer pixels using the town picture's own palette.

Opening a town runs turn setup, clears map jobs and `dragon_active`, stops map colours, and clears
buffered map keys. Only button `5` (Exit) sets `spent = budget` and returns to the map.


### 12.29 Smith/market data and startup inventory boundary

`assets/shop_data.py` decodes human smith prices (mail/plate/battle armour, broad sword/claymore,
daggers), armour HP bonuses, dagger cap (`10`), the 12-slot market price list, pointer split X
(`160`), sell price shift (`>> 1`), and sell gold cap (`150`) from `mog`.

Smith and market rules (`sim/sheet_actions.py`):
- Dagger counts compare as signed bytes, sword codes as signed longs, gold as signed words;
  updates wrap to stored widths. Armour selection uses the lowest set mask bit.
- Smith right panel uses §12.3 positions shifted by `150` px; market right panel draws stock
  inventory plus the sharp-sword icon at `(193, 95)`.
- Pointer `x` (`>= 160` buys, `< 160` sells) selects market direction. Mask buys OR into owner and
  XOR out of stock; sales reverse them. Gold addition wraps before the signed sell-cap clamp.
- Neither purchase nor sale increments the shared take-change counter; stat purchases remain
  available on sheets 5 and 6.

Campaign startup initializes inventories once after loading defaults using the shared `Rng` and
`GiftState`: four dragon-hoard item rolls + one hoard gold roll (actor-target path), six market
stock item rolls + two extra slot-`0x08` talismans (inventory-only path), one rejection-sampled
key index across the four 6-lair groups, and lair loot rolls from the decoded 4-band table in lair
order. All stock, loot, and last-gift state participate in the world hash.

### 12.30 Service rule boundary

`sim/services.py` implements pure Healer, Mystic, and Dice House transactions on `Actor`,
`Inventory`, and shared `Rng`, using rules decoded from `mog` by `assets/service_data.py`:

- **Donation state:** unsigned 16-bit `purse` and `donation` words; moving 1 gold tests source
  `!= 0` and wraps both words. Leave clears without writing `actor.gold`; accept writes `purse`.
- **Healer:** decoded minimum/HP debit (`10`), life debit (`15`), equality-only life cap (`5`),
  and small-donation reply threshold; returns remaining donation and change flags (curse, HP, life).
- **Mystic:** decoded strictly-increasing `(upper_bound, bonus)` donation table (bonus `0` beyond
  the last band), win threshold (`50`), constitution HP delta (`10`), HP floor (`1`), and stat
  floor (`1`). Picks a stat before the percent draw; applies win/loss/unchanged stat and derived
  recalculations cleanly.
- **Dice House:** decoded 11-row payout table `(face0, face1, face2, multiplier)` with random mask
  and accepted face max (`5`). Rolls three dice in order (keeping display order, sorting a copy
  for lookup), checks signed affordability, wraps gold updates, and bounds rejection loops.

### 12.31 Donation screens: healer and mystic

`sim/service_screen.py` and `assets/service_screen_data.py` implement the Healer and Mystic
screens (§12.19) as child screens of the town:

- **Opening:** selects `Small.font`, loads the screen picture (`HEA.piv` / `MYS.piv`) and shared
  `mys.cel`, positions the town hardware pointer at `(160, 170)`, draws the decoded greeting text
  list, emits four direct synth starts (`SoundKind.START`, bypassing busy bits), fades in, and
  waits for fire press + release.
- **Donation UI:** initializes `purse = actor.gold`, `donation = 0`, registers four regions
  (`-`, `+`, accept, leave), draws portrait twice + four button frames + labels + decimal numbers
  (3-character left-aligned space-padded `value % 1000`). Polling runs each VBL: successful `-`/`+`
  moves redraw and wait 2 frames (1 gold per 3 VBLs while held); leave/accept close the screen.
- **Reply & close:** redraws the picture and displays the decoded reply text list (`nothing given`,
  `refused`, `small donation`, `healed`, `plain`, `nothing to raise`, `unchanged`, or stat-specific
  raise/lower list), waits 50 frames, waits for fire, fades out, hides pointer, and resumes the
  town without spending the turn.

### 12.32 The dice house

`sim/dice_screen.py` and `assets/dice_screen_data.py` implement the Dice House (§12.21) as a child
screen of the town:

- **Entry:** returns immediately if signed `gold <= 0`. Selects `Small.font`, loads `tav.piv`
  (round palette), `dice.piv` (roll palette), and `dice.cel`, registers five bet regions (`1..5`)
  and one leave region, patches the player's five class colour shades into the round palette, and
  emits three fixed-channel synth requests.
- **Round & thrower loop:** if signed `gold <= 0`, ends. Spawns a type-`0x44` thrower job at
  `(160, 0, 100)` facing 1 on `dice.cel` with initial frame wait 5. Each pass runs job/script/draw
  ticks and prints current gold. The thrower handler idles at wait 6 when fire is not held over a
  valid bet; clicking Leave sets `done`; clicking an affordable bet deducts the stake and runs the
  throw script at wait 3 (emitting the fixed channel-3 dice sound without an extra PRNG draw).
- **Roll & exit:** rolls three dice (§12.30), hides pointer, draws dice faces on `dice.piv` in
  roll order, resolves payout against the sorted copy, displays formatted won/lost text with the
  decoded `" gp."` suffix in the roll palette, waits 20 VBLs + fire press/release, and loops until
  `done` or `gold < 0`. Exits back to the town without spending the turn.

### 12.33 Town welcome prologue and final caller acceptance

Town entry displays the decoded welcome text list (`assets/town_data.py`) with the town name
substituted into a copied `TextLine` (never mutating decoded data) on `message.piv` using
`bold.f` (narrow `width - 3` glyph advance, centred when `style & 1`). The welcome prologue runs
as blocking PAL palette fades (map fade-out -> welcome fade-in -> welcome fade-out -> town
fade-in) with no fire wait or synth start; town input begins once the town fade-in finishes.
Returning from any child screen (sheet, healer, mystic, dice house) redraws the retained town and
resets its pointer without re-running the welcome or turn setup.

### 12.34 Stonehenge implementation boundary

`sim/stonehenge.py` and `assets/stonehenge_data.py` decode and execute the Stonehenge visit
(§12.16):
- **Moonstone check:** decoded `(bit, moon_frame)` pairs determine whether the knight's moonstones
  match the current moon phase; matching builds the ending flags byte (lunar phase bits, knight
  class bit, and ending bit `0x80`), displays the quest-complete message, waits 20 ticks + fire
  press/release, and hands off to the `program` ending pass (§12.39).
- **Offer & ritual:** non-matching visits display the offer message, wait for fire, fade out, and
  open sheet `3` (where inventory regions below slot `0x14` become give-up regions). Offering an
  item plays the `Hen1.p` / `Hen1.c` / `he.a` ritual on two script jobs (with the knight's 4 class
  shades patched into the palette, 3 fixed-channel synth requests, and a decoded percent-draw
  ambient sound callback) until the ritual script signals completion, then applies the blessing
  (up to 5 lives, full HP, `life_loss = 0`). Both offered and declined paths finish through sheet
  `9` and the spent exit.
- **Blocking fade waits:** message/silent fades wait the decoded 36 PAL ticks (period 2) even if
  the palette reaches its target earlier; all state participates in session hashes.

### 12.35 Wizard gift result and dialogue boundary

`sim/rewards.py` and `assets/wizard_data.py` share the wizard gift roll (`§12.12`) across both the
Wizard's Tower visit and computer knights' daily gifts, returning an immutable gift result
(`item`, `gold`, `stat`, or `curse`, plus item slot/amount, selected stat-row index, and updated
4-entry item / 3-entry gold message cycle indices) without consuming extra PRNG draws.

Wizard dialogue uses **counted speeches** (an unsigned line count followed by NUL-terminated ASCII
lines, advancing `y` by 10 px per line) decoded from `mog` hunk 4: greeting, 4 item speeches, 3
gold speeches, 9 stat-row speeches, curse speech, and 5 farewells (omen default plus kind-specific
overrides). Item and gold farewells carry recorded `(line_index, char_offset)` substitution fields
populated into fresh string copies at render time without mutating decoded data.

### 12.36 Animated wizard caller

`sim/wizard_screen.py` and `assets/wizard_data.py` implement the three-stage animated Wizard's
Tower visit (§12.20):
- **Loading prologue:** advances the session-owned 14-entry rotating loading-message cursor on
  `message.piv` (`bold.f`), emitting the four direct map/loading synth starts, with blocking
  36-VBL fades.
- **Stage 1 (Arrival):** loads `WI2.P`, `WI1.P`, `Wi1.C` (aliased across all 5 creature frame
  slots), and `Wz.a`; patches the knight's 5 class shades into the tower palette; spawns the tower
  job on `FightCanvas` with background greeting text (`Small.font`); emits 4 direct synth starts;
  steps every 5 VBLs while sampling held fire.
- **Stage 2 (Gift):** after blocking fade, rolls the shared wizard reward once, displays `WI1.P`
  with its unpatched palette and gift speech, spawns two ordered gift jobs, and steps every 6 VBLs
  until held fire.
- **Stage 3 (Farewell):** switches immediately (no fade-out) back to the class-patched tower
  picture and tower job with the substituted farewell speech, steps every 4 VBLs until held fire,
  sets `recency = 70`, runs silent fade-out, opens sheet `9`, and exits with `spent = budget`.

### 12.37 Home-village caller

`sim/village_screen.py` and `assets/village_data.py` handle home-village visits (place ids
`21..24`, §12.14). On entry, stop map colour jobs, run turn setup, clear map jobs/input and
`dragon_active`, and run the blocking 36-VBL OUT fade over the retained map. Apply the decoded
village reward once: if signed `actor.lives < cap` (`3`), add `gain` (`1`, 8-bit wrap) without
healing HP, altering inventory, or drawing PRNG. Then open shared sheet `9` (temple); on close,
run blocking OUT fade, record last item, set `spent = budget`, and re-enter the map.

### 12.38 Valley caller, Guardian background and rewards

`sim/valley_screen.py` and `assets/valley_data.py` implement the Valley of the Gods (§12.17):
- **Key check:** compares inventory slot `0x14` for exact equality with the decoded all-keys mask
  (`0x0F`). Without all four keys, displays the missing-keys message (`message.piv`, `bold.f` with
  narrow `width - 3` advance), waits for fire press/release, fades out, and returns to the map
  without spending the turn.
- **Guardian arena:** with all four keys, shows the rotating loading message, loads picture index
  `5` of `B/test` (no `.t` compositor overlay; Guardian palette preserved) and the decoded single
  default obstacle segment, and runs the Guardian fight (§10.29).
- **Loss settlement:** settles normal fight defeat (`-1` life, HP restored), runs turn setup and
  `pick_stat`, subtracts the extra 2 lives (total 3 lives lost) and lowers the picked stat by `1`
  if above its floor (`1`), opens sheet `9`, then sets `spent = budget` and re-enters the map.
- **Win settlement:** adds decoded progress (`+3`, 16-bit wrap), clears keys, displays the
  recoloured victory message, waits for fire press/release + 10 VBLs, fades out, runs turn setup,
  makes one simulation PRNG draw (masked to bits `0..1`) to OR the rewarded moonstone bit into
  inventory slot `0x16`, and re-enters the map without spending the turn.

### 12.39 The ending pass of `program`

Stonehenge with matching moonstones stores the ending code (§12.16) in the boot flags word and
hands off to `program` (§12.34). When the ending flag bit (`0x80`) is set, `program` runs the
ending pass and finishes by restarting `mog` at the title screen with a fresh campaign.
`assets/ending_data.py` validates `program` hunk 0's CRC-32 and decodes the full plan into
`sim/ending_types.EndingPlan`; `sim/ending.EndingRun` executes it.

**12.39.1 Top level.**
1. Loading caption screen (§12.39.7).
2. Ending asset loader (§12.39.3).
3. `gap = 2`, followed by four ending scenes in order (§12.39.8).
4. Closing caption screen, wait 25 VBLs, standard fade-out (36 VBLs), and return to `mog`.

**12.39.2 Buffers and palette tables.** Ten `320×200` picture buffers (`SHOWN` plus `P1..P9`), two
screens (`SCREEN` displayed, `WORK` backbuffer), and eight 32-colour palette tables (`0..7`).
*Show Pn* copies `Pn` into `SHOWN`; *Select Pn* points `SHOWN` at `Pn`; *Prepare* copies `SHOWN`
to both screens.

**12.39.3 Loader.** Loads pictures into buffers and copies palettes into tables with optional
boot-flag tweaks: `bg5.piv` (`P5`, table 3, class), `bg5a.piv` (`P6`, table 4, class), `bg3.piv`
(`P7`, table 5, class), `bg2a.piv` (`P9`, table 7, moon then class), clear `P2`, `bg7.piv` (`P2`,
table 0), `bg8.piv` (`P3`, table 1). Loads cels into the 6-slot frame table (`dg1` 0, `li1` 1,
`ha1` 3, `co1` 2, `da1` 4, `klift1` 5 in `P4`), `ov1.cel` as overlay cel (`P8`), `co.stile` (960 B
reverse-wipe map), and `vmusic.cmp` (RNC1-unpacked).
- *Moon tweak:* tests ending bits `1, 0, 2` in order, writing 3 colours into table 7 (entries 12,
  15, 23) and 3 ramp target colours.
- *Class tweak:* tests ending bits `4, 5, 3, 6` in order, writing 4 class colours to entries `8..11`.

**12.39.4 Scene primitives.** Decoded scene steps comprise: jobs reset, blackout, fade-out
(period 2, 36 VBLs), flip, prepare, start music (`vmusic.cmp`), frame loop, stage palette,
reverse wipe setup/run, inlined sub-scenes, cell stores (`credits`, `overlay_phase`, `stage_mode`,
`staged`, `stop`, `speed`, `gap`, `left_depth`, `right_depth`), select/show buffer, spawn left or
right script, clear buffer, release colour ramp `0..2`, set draw target, wait `n` VBLs,
`PaletteTo` (period 2, 32 VBLs), print bold text list, fade to black with period `p`, `Pairs`, and
bare ticks.

**12.39.5 Frame loop, spawns, pairs and bare ticks.**
- *Frame loop:* repeats until `stop` is set by handler 0 on script completion: stamp tick, run
  finished-script handlers, step active scripts (§12.39.9), draw `ov1.cel` overlay if `credits` is
  set, flip, restore work screen from `SHOWN`, apply stage palette on first frame (`2`: fade at
  period 2, `3`: fade to black, `5`: blackout, else immediate), and wait until `speed + gap` ticks.
- *Spawns:* left starts at `(160, 0, 100 + left_depth, flags=1)`, right at
  `(120, 0, 100 + right_depth, flags=3)` (mirrored).
- *Pairs:* toggles side (`left`/`right`) across 5 script entries, running a 16-pass counted frame
  loop per entry.
- *Bare ticks:* `n + 1` paced script/flip/restore passes without stop test, overlay, or stage
  palette.

**12.39.6 Script callbacks the ending uses.** Five decoded `0xB4` callbacks: create 3 colour
ramps (rate 5, repeat 0), single 8-tick palette flash, 6-flash lightning series (`20, 2, 20, 5, 10,
5` tick gaps + 2-tick flashes + 50-tick hold), decrement reverse-wipe step, and stop reverse wipe.

**12.39.7 Caption screen.** Blackout, decode `message.piv`, print linked text list (`bold.f`),
patch palette entries `1..5` with the decoded dark-red ramp, and `PaletteTo` (period 2, 32 VBLs).

**12.39.8 Decoded sequence.** Loading caption -> loader -> `gap = 2` -> Scene 1 (`bg2a` with
`vmusic.cmp` + 3 moon ramps, then `bg3` Stonehenge circle) -> Scene 2 (`bg5`, pairs, bare ticks) ->
Scene 3 (`bg5a`/`bg5`/`bg5a`) -> Scene 4 (reverse panorama wipe on `co.stile` / `bg7`, then `bg8`
with 5-line closing text, 500-tick hold, period-6 fade to black) -> closing caption -> wait 25 ->
fade out -> `mog`.

**12.39.9 Job pool and script interpreter.** 40-slot job pool, bubble-sorted by `depth` before
each script pass. Draw opcodes (`0x00..0x7F`, 6 bytes) draw cel slot `(op & 0x1F) >> 2` with
`x = job.x + dx` (or `job.x - dx - w` when mirrored) and `y = dy + height + depth`, stamping into
`SHOWN` when `flags & 0x10`. Control opcodes: `0x80` (facing), `0x84` (jump / deferred jump),
`0x88` (loop 1; count 0 uses `tick & 0x1F` or 1), `0x8C` (motion), `0x94`/`0xFE` (loop 2), `0xA0`
(move), `0xA4` (sound), `0xB4` (callback), `0xC0` (free job), `0xD4` (clear loop state), and
`0xFF` frame markers (`0x00` yield, `0xFE` loop-2 step, `0xFF` end script).

**12.39.10 Player model.** `sim/ending.EndingRun.advance()` steps one VBL: ticks
`ProgramPalette` (live palette, colour registers, active fade, and 6 ping-pong ramp slots),
advances the tick counter, and executes waits/frames. `app/ending_screen.EndingPixels` manages the
10 picture buffers, displayed/work screens, `ov1.cel` overlay draws, `bold.f` text (`width - 2`
advance, centred on 320), and the `co.stile` reverse wipe (`progress` `1000` down to `< 200` in
decrementing steps). Input is ignored during the ending; all state participates in session hashes.

### 12.40 Meeting and dragon-hoard callers

`sim/meeting_screen.py` and `assets/meeting_data.py` implement knight meetings (§12.18) and
dragon-hoard settlement (§11.10) using rules decoded from `mog`:

- Keep original turn owner separate from the sheet owner and duel pair. Clear map input/jobs and
  `dragon_active` on entry; human meetings do not spend remaining movement (computer arrivals retain
  their exhausted budget continuation).
- **Pre-fight checks:** if the defender has `frog_days != 0` or `lives == 0`, skip the fight and
  settle for the first knight. Otherwise a human defender holding a protection scroll (slot `0x12`)
  sees the recoloured protection message (defender name substituted into a copied `TextLine`),
  waits for press/release, and opens sheet `9` (clearing `last_item = 0xFFFF`, controlled by the
  defender). Using slot `0x12` cleanly with `bad_luck == 0` avoids the fight; a failed roll marks
  the defender as the duel's confused knight (direction inversion, §10.19). Two computer knights
  return without fighting.
- **Duel & settlement:** settles both defeats once (`hp` restored, `-1` life), clears `bad_luck`,
  and retains the last frame through OUT. Both defeated opens sheet `9` for a human first knight.
  A computer winner gains decoded progress and runs ordered loot transfer (§9.4). A human winner
  opens sheet `1` with winner on the left and loser on the right (allowing one take when signed
  `loser.lives > 0`, then transitioning to sheet `9`; nonpositive signed `lives` clears changes so
  the loser can be emptied). Acquisition (`8`) and Wyrm (`11`) scrolls clear changes on entry so
  they work cleanly inside meeting, protection, and hoard sheets.
- **Dragon hoard:** a natural dragon fight win marks `dragon.lives = 0xFF`, awards decoded dragon
  progress once, and opens sheet `10` over the persistent dragon inventory/gold; `spent = budget`
  is deferred until the hoard sheet closes. All meeting/hoard caller state participates in session
  hashes.

### 12.41 Campaign acceptance replay

Verification drives `GameSession.step_tick` exclusively with serializable `InputFrame`s: starting
at the title with seed `0x2468ACE1` and four human ports, selecting all four knights, clearing
lair 19 through natural combat waves and loot collection, purchasing a healing potion in Highwood,
and advancing turns through the first lunar phase change and Next Day acknowledgement.

Every wait and navigation loop is bounded and fails on unexpected scenes. Replaying the serialized
recording in a fresh session matches every checkpoint hash (rendered and unrendered replays produce
identical hashes). Bold message screens (`town welcome`, `Stonehenge`, `Valley`, `meetings`) all
apply narrow `width - 3` glyph advance via copied `TextLine` records without mutating decoded data.

### 12.42 The intro pass of `program` and the `mog` title & knight-select screens

When `program` boots with the ending flag bit clear (`boot_flags == 0`), it runs the intro pass
before loading `mog`. Like the ending pass (§12.39), the intro uses the shared 10 picture buffers
(`SHOWN`, `P1..P9`, `SCREEN`, `WORK`), 8 palette tables, 40-slot job pool, script interpreter,
`ProgramPalette`, foreground overlay (`ov1.cel`), caption screen, and script callbacks.
`assets/intro_data.py` decodes both the `program` intro plan (`sim/intro.py`) and the `mog`
title-menu and knight-select screen layouts at runtime.

**12.42.1 Intro top level.**
1. Initialize music state, `gap = 0`, `speed = 2`, and run fade-out.
2. Run the intro loader (§12.42.2); if the player skipped during loading, jump directly to `mog`.
3. Run the forward panorama wipe (§12.42.4) and set `gap = 4`.
4. Play seven story scenes in order (with mid-sequence buffer setup between Scenes 2 and 3, §12.42.5):
   - Scene 1: five torch-bearing druids marching (`bg1b.piv`),
   - Scene 2: five druids approaching Stonehenge (`bg2.piv` + `ov1.cel`),
   - Scene 3: Stonehenge circle, pairs, and central altar (`bg3.piv`),
   - Scene 4: High Druid on `bg4.piv`, then cloud vortex with lightning flashes on `bg5a.piv`,
   - Scene 5: Knight drawing broadsword on `bg2a.piv` (`ov1.cel` phase 2),
   - Scene 6: Knight entering Stonehenge circle (`bg3.piv`),
   - Scene 7: High Druid dubbing the kneeling knight (`bg5a.piv`).
5. Fade out, show opening quest caption (`message.piv`) for 420 VBLs, fade out, detach module
   music, and enter `mog`.

**12.42.2 Intro loader.** Interleaves disk asset loads (`mindscape`, `bg1a.piv`, `intro.stile`,
`bg1c.piv`, `bg1b.piv`, story pictures `bg4/bg5a/bg3/bg2/bg2a.piv` with class-palette tweaks on
tables `4..7`, animation cels `au1/li1/da1/ha1/dw1.cel` into slots `0, 1, 4, 2, 3`, `ov1.cel`,
and `music.cmp` RNC1-decompressed) with four progress display steps (§12.42.3), checking the user
skip latch after each stage.

**12.42.3 Progress screens.** Each progress step checks for a skip key and runs a shared period-2
fade-to-gold tail across five animated palette entries `(5, 9, 10, 11, 12)` decoded from `program`
(waiting `period << 4` = 32 VBLs when revealing a new stage):
- *Step 0:* fade out `mindscape` (36 VBLs), compose `intro.stile` at `progress = 0` (full moon),
  and fade in the moon backdrop.
- *Step 1:* draw title banner (`bold.f` frame `0x49` at `(9, 60)`), wait 8 VBLs, and fade the
  banner from black to gold.
- *Step 2:* flash the five ramp entries to white (`0x0FFF`, period 1, 16 VBLs), wait 2 VBLs,
  restore the clean moon, and proceed to Step 3.
- *Step 3:* flash current text to white (16 VBLs), render the next of the 6 decoded credit text
  lists (`page < 6`), and fade from black to gold over the clean moon.

**12.42.4 Forward progress wipe.** Patches entries `9..12` of palette table 0 with decoded words
and scrolls `progress` from `0` to `1000` across the `intro.stile` panorama using an 11-entry
`(threshold, step)` speed curve decoded from `program`. When `wipe_step` reaches `4`, starts
`music.cmp` playback; each scroll step paces by `speed + gap` ticks. At `progress == 1000`, copies
the final frame to `WORK` and `SHOWN`.

**12.42.5 Mid-intro picture setup and `Series`.** Copies `(P5, table 3) -> (P2, table 0)`,
`(P6, table 4) -> (P3, table 1)`, and `(P7, table 5) -> (P4, table 2)` between Scenes 2 and 3.
The `Series` primitive spawns a list of left-facing scripts in sequence, running a counted frame
loop from `first_frame` up to `16` passes after each spawn.

**12.42.6 `mog` title menu and knight-select screen layouts.** Decoded at runtime from `mog` by
`assets/intro_data.py`:
- *Title menu:* backdrop `ch.piv`, `bold.f`, `sel.cel`; cursor `x = 50` and four decoded cursor
  `y` positions (`85, 110, 148, 168`); title banner `bold.f` frame `0x49` at `(5, 10)`; cursor
  arrow `sel.cel` frame `0`; decoded main menu text list with dynamic player-count digits and
  decoded gore on/off strings (bold writer narrow `width - 3` advance, centred on `span = 319`).
- *Knight-select screen:* 32-word decoded palette, decoded heading text list, four portrait `x`
  positions (`12, 88, 164, 240`) at `y = 80`, portrait frames `2 + index`, highlight frame `1`,
  selected-knight name coordinates `(50, 50)`, and four 22-byte space-padded knight name buffers
  decoded by portrait slot `0..3` (Blue, Yellow, Green, Red).

## 13. Host Presentation (not original; ADR-009)

Nothing in this section is original behaviour. Presentation starts from the RGB image produced
by the palette lookup of the 320×256 indexed canvas, and ends at the window. It never writes to
the canvas, the palette, any `sim/` state or the recorded input, so replay hashes are identical
under every setting.

### 13.1 Source image

- The canvas is 320×256 (a PAL low-resolution frame). The game's 320×200 playfield sits at
  rows 28..227 (`PLAYFIELD_Y_OFFSET`); the rows above and below are border (normally colour 0).
- **Crop** selects the source rectangle: `full` (320×256) or `playfield` (320×200 at y = 28).
- **Pixel aspect** selects the shape of one source pixel: `square` (1:1), or `pal`, where the
  full 320×256 frame fills a 4:3 display, so one pixel is (4/3) / (320/256) = 16/15 as wide as it
  is tall. The pixel shape does not depend on the crop.

### 13.2 Destination rectangle

For a window of W×H output pixels, a source of w×h pixels and a pixel aspect a (horizontal
scale per unit of vertical scale: 1 or 16/15):

- **fit:** vertical scale `s = min(H / h, W / (w·a))`, horizontal scale `s·a`.
- **integer:** vertical scale `k = max(1, floor(min(H / h, W / (w·a))))`. With square pixels
  the horizontal scale is also k. With `pal` pixels the destination width is `round(k·a·w)`,
  drawn with the sharp-bilinear rule below on that axis only, because `k·16/15` is not a whole
  number for k < 15.
- **sharp-bilinear:** the fit size, sampled as if the source were first enlarged by the whole
  part of the scale with nearest-neighbour, then filtered bilinearly to the final size. Each
  source pixel then covers the same width to within one blended output pixel at its edge, and
  no source column is skipped or doubled.
- The destination size is rounded to whole output pixels and centred. The remainder of the
  window is black (or the surround of §13.5).

### 13.3 Scanlines

Scanlines are computed in output space. For an output pixel row y inside the destination,
the source-row phase is `fract((y + 0.5 − dest_y) / s_y)`, where `s_y` is the vertical
scale. Rows in the lower half of a source row (phase ≥ 0.5) are darkened by a fixed factor
(0.82). With an integer vertical scale every source row produces the same pattern, so there is
no banding.

### 13.4 Filter chain

Fixed order: indexed canvas → palette lookup → RGB canvas → crop → preset passes → scaling
to the destination of §13.2 → window. A preset is an ordered list of passes; each pass
(`PostPassSpec` in `render/postfx.py`) names its integer output scale `(scale_x, scale_y)`
relative to its input, its input-texture sampling mode (`nearest` or `linear`), its GLSL 330
core shader pair, and optional custom uniforms. Pass 0 crops the 320×256 RGB canvas to
`SourceRect` (`u_in_origin`, `u_in_size`); subsequent passes read the full intermediate texture
`(0, 0, prev_w, prev_h)` produced by the preceding pass. Any pass whose shader declares
`u_orig_tex` also receives the original RGB canvas texture bound on texture unit `1` alongside
its cropped source rectangle (`u_orig_origin`, `u_orig_size`, `u_orig_tex_size`, ADR-009),
allowing multi-pass pixel-art scalers to combine intermediate classification maps with exact
original RGB texels without affecting single-input passes. `faithful` has no passes (even
pixels, no effects). `scanlines` adds §13.3 in the final viewport presentation step. `crt`
(§13.4.1) runs a two-pass separable source-resolution bloom in the post-process chain
followed by a native-resolution CRT presentation pass. `smooth` (§13.4.2) runs a 4×
edge-directed upscaling pass in the post-process chain before final viewport presentation.
`scalefx` (§13.4.3, ADR-009) runs a four-pass custom ScaleFX 3× edge-resolving
upscaling chain before final viewport presentation.
Switching presets or pass lists releases the intermediate framebuffers, textures, vertex arrays
and shader programs of the previous chain.
Passes run on RGB values, so palette effects (fades, colour cycling, recoloured messages,
pulses) need no change. In the game window and inspector, `F9` (`Shift+F9` to cycle backwards)
cycles the active `FilterPreset` at runtime; `WindowController` consumes the press and release
before `InputRouter`, so preset switches never affect simulation state or replay recordings.

#### 13.4.1 CRT preset (`render/shaders/crt.*`)

The `crt` preset models four physical properties of a PAL RGB CRT monitor in linear light
($\gamma = 2.2$), implemented from published descriptions of CRT optics:

1. **Light phosphor bloom (intermediate chain passes):** two separable 9-tap Gaussian passes
   (`crt_bloom_h.frag` and `crt_bloom_v.frag`, $\sigma \approx 2.0$ source pixels) run in
   `PostProcessChain` at 1× cropped source resolution (`320×256` or `320×200`). Pass 0 converts
   cropped canvas pixels to linear light and extracts highlights through a smooth luminance knee
   (`[0.12, 0.65]`). Intermediate values are square-root encoded in RGBA8 to prevent 8-bit
   banding in dark tails. When `crt_bloom == 0.0`, no bloom passes are executed.
2. **Optional barrel curvature and rounded bezel mask:** in the final destination-resolution pass
   (`crt.vert` / `crt.frag`), centred viewport coordinates $c \in [-1, 1]^2$ undergo an
   axis-coupled barrel warp $c' = c + c \cdot (c_y^2, c_x^2) \cdot k$ where $k$ is
   `crt_curvature` (`0.0..0.3`). Edge midpoints remain flush with the letterboxed viewport while
   corners curve inward; an aspect-corrected rounded-rectangle signed distance field smoothly
   feathers the glass bezel over ~1.5 output pixels. Setting `crt_curvature = 0.0` disables both
   warp and corner masking.
3. **Intensity-dependent scanline beam profile:** horizontal sampling uses analytic
   sharp-bilinear reconstruction to keep 1-pixel art crisp under curvature. Vertically, the two
   nearest source rows are combined in linear light using a Gaussian spot weight whose sharpness
   narrows for dark pixels and widens for bright pixels (`crt_scanlines` in `0.0..1.0`; `0.0`
   reduces to flat linear interpolation). Evaluating the beam from continuous source-row offsets
   eliminates moiré banding at arbitrary output resolutions and under barrel warp.
4. **Phosphor mask:** applied in output pixel coordinates (`gl_FragCoord.xy`) with gentle
   average-luminance compensation:
   - `aperture`: 3-pixel vertical RGB phosphor stripes repeating every 3 output columns.
   - `shadow`: 3-column × 2-row staggered RGB phosphor triads with subtle horizontal slot bridges.
   - `none`: no phosphor mask.

#### 13.4.2 Edge-smoothing preset (`render/shaders/smooth.*`)

The `smooth` preset is a custom GLSL 330 core xBR-style edge-directed 4× upscaler
(`smooth.vert`, `smooth.frag`) executed as a single intermediate `PostProcessChain` pass
(`scale_x = 4, scale_y = 4`, nearest input sampling, integer `texelFetch` clamped strictly inside
`SourceRect` so overscan border rows never bleed into `playfield` crop), applied before the final
§13.2 viewport presentation pass:

1. **Perceptual colour metric:** each pixel in the 21-texel 5×5 cross stencil around the source
   pixel $E$ (the 5×5 grid minus its four outer corners) is converted to weighted YUV
   ($Y = 0.299R + 0.587G + 0.114B$, $U = -0.14713R - 0.28886G + 0.436B$,
   $V = 0.615R - 0.51499G - 0.10001B$) with Manhattan perceptual distance
   $\operatorname{df}(A, B) = 48|\Delta Y| + 7|\Delta U| + 6|\Delta V|$ on $[0, 1]$ RGB. Two
   pixels are perceptually similar when $\operatorname{df}(A, B) \le 2.0$.
2. **Symmetric four-corner edge detection:** all four corners of $E$ (bottom-right, bottom-left,
   top-left, top-right) are evaluated by exact 90° rotations of one canonical rule on the 13-texel
   corner neighbourhood $(E, F, H, I, B, D, A, C, G, F_4, H_5, I_4, I_5)$. Along the canonical
   bottom-right corner:
   - Edge discontinuity along the $F\text{--}H$ diagonal:
     $w_e = \operatorname{df}(E, C) + \operatorname{df}(E, G) + \operatorname{df}(I, F_4) + \operatorname{df}(I, H_5) + 4\,\operatorname{df}(F, H)$.
   - Perpendicular discontinuity along $E\text{--}I$:
     $w_i = \operatorname{df}(F, B) + \operatorname{df}(F, I_4) + \operatorname{df}(H, D) + \operatorname{df}(H, I_5) + 4\,\operatorname{df}(E, I)$.
   - An edge is accepted only when $E$ differs perceptually from both $F$ and $H$,
     $w_e \cdot 1.15 + 0.5 < w_i$ (clear directional dominance margin), $F$ and $H$ agree along
     the edge ($\operatorname{df}(F, H) < 0.5 \min(\operatorname{df}(E, F), \operatorname{df}(E, H))$),
     at least one side has local orthogonal continuity (anti-dither guard:
     $\operatorname{eq}(E, B) \lor \operatorname{eq}(E, D) \lor \operatorname{eq}(F, I) \lor \operatorname{eq}(H, I)$),
     and $E$ is not a 90° solid box corner
     ($\neg(\operatorname{eq}(E, B) \land \operatorname{eq}(E, D) \land \operatorname{eq}(E, A) \land \neg\operatorname{eq}(E, C) \land \neg\operatorname{eq}(E, G))$).
3. **Slope classification and analytic subpixel blending:** accepted corners are classified as
   2:1 shallow ($2\,\operatorname{df}(F, G) \le \operatorname{df}(H, C)$ with $E, D \not\approx G$,
   line $u + 2v = 2.0$), 1:2 steep ($2\,\operatorname{df}(H, C) \le \operatorname{df}(F, G)$ with
   $E, B \not\approx C$, line $2u + v = 2.0$), or 45° diagonal (line $u + v = 1.5$), with crisp
   subpixel antialiasing over one 4× subpixel width. The corner colour is whichever of $F$ or $H$
   is perceptually closer to $E$; overlapping corner weights combine symmetrically without
   directional bias.
4. **Dither and palette-cycling stability:** the orthogonal-support anti-dither gate, edge
   similarity bound, and 15% dominance margin keep checkerboard and multi-shade dithered textures
   (such as the map's forests) un-sliced and rock-solid across palette cycling without crawling.
5. **Final viewport presentation:** when an intermediate pass scales the texture (e.g. 4×),
   `_present_standard` keeps exact `NEAREST` sampling on any `integer` axis where the destination
   size is an exact positive multiple of the intermediate pass size (e.g. 4× at 1080p `full`, 8× at
   4K), and switches to `LINEAR` on axes whose destination is not an exact multiple (e.g. 3× at
   960×768 or 1366×768) so subpixels are never dropped or unevenly duplicated.

#### 13.4.3 Multi-pass ScaleFX preset (`render/shaders/scalefx_*.frag`, ADR-009)

The `scalefx` preset is a custom GLSL 330 core four-pass ScaleFX 3× edge-resolving pixel-art
upscaler executed in `PostProcessChain` before the final §13.2 viewport presentation pass. All
four passes reuse `DEFAULT_POST_VERT`, use `PassSampling.NEAREST`, and sample texels strictly
via integer `texelFetch` clamped inside the active crop (`SourceRect` for `u_orig_tex` and pass 0;
`[0, W-1] × [0, H-1]` for passes 1–3) so overscan border rows never bleed into `playfield` crop:

1. **Pass 0 — Perceptual edge-distance metric (`scalefx_metric.frag`, 1×1):**
   For each cropped source pixel $E = (x, y)$, compute the normalized Redmean perceptual RGB
   distance $d(A, B) \in [0, 1]$:
   $$d(A, B) = \sqrt{\frac{(2 + \bar{r})\Delta_r^2 + 4\Delta_g^2 + (3 - \bar{r})\Delta_b^2}{9}},
     \qquad \bar{r} = \tfrac{1}{2}(A_r + B_r), \quad \Delta = A - B.$$
   Store the four non-redundant neighbour distances in `RGBA8`:
   - `r` = $d(E, (x + 1, y))$ (right)
   - `g` = $d(E, (x, y + 1))$ (down)
   - `b` = $d(E, (x + 1, y + 1))$ (down-right)
   - `a` = $d(E, (x - 1, y + 1))$ (down-left)
   Every horizontal, vertical, and diagonal adjacency in the image is stored once and recovered by
   Pass 1 via `texelFetch` on $E$ and its $(-1, 0)$, $(0, -1)$, $(-1, -1)$, and $(+1, -1)$
   neighbours.

2. **Pass 1 — Corner interpolation strength (`scalefx_strength.frag`, 1×1):**
   For each pixel $E$, evaluate its four corners (`r = TL`, `g = TR`, `b = BR`, `a = BL`) by
   symmetric 90° rotations of one canonical bottom-right corner rule on the 3×3 neighbourhood
   $(A, B, C; D, E, F; G, H, I)$ using Pass 0's distances:
   - Similarity threshold $T = 0.40$ (two pixels are perceptually equal when $d \le T_{\text{eq}}$
     with $T_{\text{eq}} = 0.08$, and eligible to bridge a diagonal edge when $d(F, H) < T$).
   - Local corner clearance:
     $$\operatorname{clr}(d_{\text{diag}}, d_1, d_2)
       = \max\!\left(0,\; 1 - \frac{d_{\text{diag}}}{T}\right) \cdot \min(d_1, d_2).$$
   - The canonical `BR` corner (diagonal $F\text{--}H$ cutting $E$ from $I$) requires:
     - $E$ differs perceptually from both $F$ and $H$ ($d(E, F) > T_{\text{eq}}$ and
       $d(E, H) > T_{\text{eq}}$);
     - $F$ and $H$ agree more closely than the corner contrast
       ($d(F, H) < 0.5 \min(d(E, F), d(E, H))$);
     - **Anti-dither orthogonal-support gate:** at least one side of the corner connects
       orthogonally to a matching neighbour
       ($\operatorname{eq}(E, B) \lor \operatorname{eq}(E, D) \lor \operatorname{eq}(F, I) \lor \operatorname{eq}(H, I)$),
       preventing checkerboard and multi-shade dithers (such as the map's forests) from slicing
       or crawling under palette cycling;
     - **90° solid box-corner guard:** reject axis-aligned solid rectangle corners
       ($\operatorname{eq}(E, B) \land \operatorname{eq}(E, D) \land \operatorname{eq}(E, A) \land \neg\operatorname{eq}(E, C) \land \neg\operatorname{eq}(E, G)$)
       so UI frames, doors, and bitmap glyph boxes remain crisp.
   - Store $s_{\text{BR}} = \operatorname{clamp}(\operatorname{clr}(d(F, H), d(E, F), d(E, H)), 0, 1)$
     (and its three 90° rotations) in `RGBA8`.

3. **Pass 2 — Global junction resolution and slope classification (`scalefx_resolve.frag`, 1×1):**
   Reads Pass 1's corner strengths across the 3×3 neighbourhood so every shared 2×2 junction is
   resolved identically by all four touching pixels:
   - **2×2 diagonal competition:** in junction $\{E, F; H, I\}$, diagonal $F\text{--}H$ has
     combined weight $w_{FH} = E_{\text{BR}} + I_{\text{TL}}$ and competing diagonal $E\text{--}I$
     has combined weight $w_{EI} = F_{\text{BL}} + H_{\text{TR}}$. Corner $E_{\text{BR}}$ survives
     if and only if $E_{\text{BR}} > 0$ and $w_{FH} > w_{EI}$ (exact ties suppress both diagonals
     to preserve symmetry).
   - **Multi-slope classification:** each surviving corner at $E$ inspects adjacent surviving
     corners along its horizontal and vertical runs to classify the cut as:
     - `0` — no cut;
     - `1` — 45° diagonal cut;
     - `2` — 2:1 shallow horizontal slope (e.g. `BR` paired with horizontal continuation where
       $D$'s `BR` is inactive and $F$'s `TL` is active across the step, or symmetric partner);
     - `3` — 1:2 steep vertical slope (symmetric vertical counterpart);
     - `4` — 3:1 extended horizontal slope (2:1 horizontal run extending across an additional
       unopposed neighbour pixel without conflicting opposite corner);
     - `5` — 1:3 extended vertical slope (symmetric vertical counterpart).
   - Pack the four discrete codes (`r = TL`, `g = TR`, `b = BR`, `a = BL`) as `code / 255.0` into
     `RGBA8`.

4. **Pass 3 — 3×3 subpixel synthesis (`scalefx_interp.frag`, 3×3):**
   Reads Pass 2's resolved corner codes from `u_input_tex` (unit 0) and original cropped RGB
   colours from `u_orig_tex` (unit 1). Each source pixel $E$ produces a 3×3 subpixel block
   $(s_x, s_y) \in \{0, 1, 2\}^2$:
   - The center subpixel $(1, 1)$ always keeps exact $E$, preserving 1-pixel outlines, thin lines,
     and small bitmap font stems (`Small.font`).
   - For each active corner (shown in canonical `BR` orientation; `TL`, `TR`, `BL` follow exact
     90° rotations), let $C_{\text{BR}}$ be whichever of $F$ or $H$ is perceptually closer to $E$:
     - Code `1` (45°): assigns corner subpixel $(2, 2) \leftarrow C_{\text{BR}}$.
     - Code `2` (2:1 horizontal): assigns $(2, 2)$ and bottom-midpoint $(1, 2) \leftarrow C_{\text{BR}}$.
     - Code `3` (1:2 vertical): assigns $(2, 2)$ and right-midpoint $(2, 1) \leftarrow C_{\text{BR}}$.
     - Code `4` (3:1 horizontal): assigns $(2, 2)$, $(1, 2)$, and $(0, 2) \leftarrow C_{\text{BR}}$
       (only when `BL == 0`, so opposing corners never overwrite each other).
     - Code `5` (1:3 vertical): assigns $(2, 2)$, $(2, 1)$, and $(2, 0) \leftarrow C_{\text{BR}}$
       (only when `TR == 0`).
   - If two adjacent corners both claim the same edge midpoint (e.g. `BL == 2` and `BR == 2` both
     claiming $(1, 2)$), the midpoint averages their two target colours symmetrically to avoid
     directional bias.
   - Final viewport presentation follows the same rule as §13.4.2 item 5: `_present_standard`
     keeps exact `NEAREST` on any `integer` axis that is an exact multiple of the 3× output
     (e.g. `960×768` or `1920×1200`), and switches to `LINEAR` on non-multiple axes so no 3×
     subpixels are dropped.

### 13.5 Surround (optional)

When the window is wider than the letterboxed destination (`dest_width < window_width`), the side
bars (and any remaining frame margin outside the game viewport) may be decorated before the game
viewport is drawn on top. The game image itself is never cropped, stretched, or altered:

- **`off` (default):** skips surround entirely and clears the window to black, remaining
  byte-identical to §13.2.
- **`solid`:** clears the window to the configured `#RRGGBB` colour (`surround_color`, default
  `#101014`) before presenting the game viewport. Allocates zero extra GPU textures.
- **`blur`:** downsamples the cropped RGB canvas (`SourceRect`, clamped strictly inside crop bounds
  so overscan rows never bleed into `playfield` crop) into an `80×64` ping-pong RGBA8 texture pair
  in `render/postfx.py` (`SurroundRenderer`), runs four separable 9-tap Gaussian blur passes
  (`H → V → H → V`, effective $\sigma \approx 13\text{--}17$ source pixels), and draws the
  stretched ambient backdrop across the full window with `surround_brightness` darkening
  (`0.0..1.0`, default `0.28`), a gentle outer vignette, a soft dark edge shadow bordering the game
  viewport rectangle, and sub-LSB gradient dithering ($\pm 0.5/255$, suppressed at zero brightness)
  to prevent 8-bit dark-gradient banding. Switching away from `blur` (or resizing to a window no
  wider than the destination) immediately releases the two ping-pong textures.
- When `dest_width >= window_width` (no side bars), surround is inactive and any top/bottom
  letterbox remains black.

### 13.6 Refresh pacing

The simulation advances one tick per 20 ms of host time (§7.1); presentation never changes
that. A displayed frame shows the latest completed tick. On a display refreshing at a
multiple of 50 Hz (n × 50 Hz), each tick should be shown for exactly n refreshes. In exclusive
fullscreen, a 50 Hz mode may be requested when the display lists one. With vsync off or a
variable-refresh display, present once per tick. On 60 Hz, ticks are shown for one or two
refreshes (unavoidable without blending). Blending or interpolating between ticks is not
allowed (ADR-009).

### 13.7 Settings

The `[display]` table of `config.toml` holds the settings. A CLI flag beats the file, which
beats the default. An unknown key or a wrong type or value is a `ConfigError`, so a typo never
silently falls back to a default:

| Key | Type / values | Default | CLI |
|---|---|---|---|
| `scale` | integer 1..8: initial window size, in canvas pixels | 3 | `--scale` |
| `filter` | `faithful`, `scanlines`, `crt`, `smooth`, `scalefx` | `faithful` | `--filter` |
| `scale_mode` | `integer`, `sharp-bilinear`, `fit` | `integer` | `--scale-mode` |
| `aspect` | `square`, `pal` | `square` | `--aspect` |
| `crop` | `full`, `playfield` | `full` | `--crop` |
| `fullscreen` | `off`, `desktop`, `exclusive` | `off` | `--fullscreen` |
| `vsync` | boolean | true | `--vsync` / `--no-vsync` |
| `crt_mask` | `aperture`, `shadow`, `none` | `aperture` | — |
| `crt_mask_strength` | float 0.0..1.0 | 0.25 | — |
| `crt_scanlines` | float 0.0..1.0 | 0.65 | — |
| `crt_curvature` | float 0.0..0.3 | 0.08 | — |
| `crt_bloom` | float 0.0..1.0 | 0.22 | — |
| `surround` | `off`, `blur`, `solid` | `off` | `--surround` |
| `surround_brightness` | float 0.0..1.0 | 0.28 | — |
| `surround_color` | `#RRGGBB` hex string | `"#101014"` | — |

### 13.8 Gamepad input

The window host opens up to four pygame joysticks in device order at startup. The input
router owns each open joystick for the duration of its connection. Device-added events supply
a device index for opening the joystick. Motion, button and removal events identify the
opened joystick by its instance ID. Keep each connected joystick in its assigned player slot.
On removal, clear that slot's held and pending input. Assign a newly opened joystick to the
first free slot. The router samples normalized player inputs for the existing 50 Hz tick.

### 13.9 Main menu entry

The host opens the main menu when the intro finishes or the player skips it. On entry,
the menu records the current movement and fire state. A held direction or fire button
therefore requires a new edge before it moves the cursor or confirms a selection.
Practice uses two knights and retains the configured campaign player count. Either
Practice outcome finishes the fight's fade and opens the main menu with its palette and
title music. The intro plays on the title scene.

Similarly, on any transition into the overworld (or when the active knight changes on the
overworld), the host records whether the active knight's fire or confirm button is already
held and masks map `FIRE` until that button is released. This prevents a gamepad fire press
held across game start or screen return from immediately entering the knight's home village
or another overlapping map node. The latch state is hashed in session checkpoints and stored
in `CampaignCheckpoint.map_fire_latch`.

### 13.10 Live display preview

F10 opens a game-window panel over the current scene. Up and Down select a row,
and Left and Right edit the selected value in a draft. The CRT preset exposes mask
type and strength, scanline strength, curvature and bloom. F9 cycles the draft
preset while the panel is open. Enter applies the draft for the running session,
and Escape or F10 discards it. The usual fullscreen shortcuts work in the panel.

The game continues to advance and present the current scene. The host consumes
the panel's keyboard events before input sampling. Draw the panel after the
presentation pass using the existing bitmap font and a separate texture so the
panel stays legible under all filters. The preview has no indexed canvas, replay,
simulation or configuration-file state.

### 13.11 Campaign save and load

The optional `[gameplay] save_load` setting enables F8 in the main menu and the
overworld. The host suspends ticks in the panel and consumes its keys. The main
menu offers Load. The overworld offers Save and Load. A single `campaign-save.json`
file beside the config holds the checkpoint. Save replaces it atomically.

Version 3 stores typed campaign cells (with per-job attack/hurt lists inside
`map_jobs.jobs`, explicit `IntEnum` AI phase state on `fights.drake`, `Actor.block_latched`, and
no legacy knight shadow mirror or shared list buffers) and a deterministic
checkpoint hash. The
save identifies the original program and gameplay executables by digest. Loading
reconstructs shared actor, inventory and PRNG references, decodes static tables
from the current disks, and verifies the checkpoint before switching sessions.
Map dragon rendering is restored from draw commands referencing the user's assets.
Recorded input after loading starts a replay with the saved checkpoint as its
initial state. The original seed-based replay format remains readable.

### 13.12 SDL input diagnostics (not original)

HardDaysEngine provides a standalone, opt-in diagnostic tool (`harddaysengine-input-diagnostics`) for
investigating hardware- and connection-specific input issues (such as Xbox controllers behaving
differently over USB vs Bluetooth). It collects raw SDL device metadata and input event streams
without altering gameplay mappings (`app/input.py`) or replay serialization.

#### 13.12.1 Scope, isolation and capture mode

- **Layer isolation:** Lives only in `cli/` (`cli/input_diagnostics.py`) and `app/`
  (`app/input_diagnostics.py`). It must never import or invoke `sim/`, `render/`, `assets/`,
  `GameSession`, `InputRouter`, OpenGL/ModernGL, audio, or `.adf` disk loaders.
- **Supported runtime:** `pygame-ce >= 2.5.2` on SDL 2.x (verified on `pygame-ce 2.5.8` with
  SDL `2.32.10` and Python 3.12). Uses `pygame.event`, `pygame.key`, `pygame.joystick`, optional
  `pygame._sdl2.controller` (guarded underscored module, as in ADR-007), and optional
  `pygame._sdl2.touch`.
- **Background gamepad capture:** Before initializing SDL, the tool sets
  `SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1` via `os.environ.setdefault` so joystick and
  game-controller events are delivered even while the terminal holds focus or no window is open.
- **Lightweight capture window vs headless mode:** SDL2 delivers OS keyboard and mouse events
  only to a focused SDL window, whereas joystick/controller and queued events arrive without one.
  The tool never starts the game window (no OpenGL context, no renderer, no disk assets). By
  default it opens a minimal plain-SDL software surface (e.g., `320×120`) to accept OS keyboard,
  mouse, wheel, text, touch, and window-close (`QUIT`) events. Passing `--no-window` disables the
  surface explicitly. If display initialization fails (for example on headless Linux CI without
  `DISPLAY`) or `SDL_VIDEODRIVER` is `dummy`/`offscreen`, the tool falls back to console-only
  capture without failing and records `capture_window: false` (plus a non-fatal
  `capture_window_note` when init failed) in `session_start`.
- **Clean shutdown:** Stops on SDL `QUIT`, `SIGINT` (`Ctrl+C`), `SIGTERM`, `--duration` expiry,
  or hitting `--max-records`. Shutdown always flushes pending coalesced bursts, emits
  `session_end`, flushes/closes any open report file, and releases open SDL device handles.

#### 13.12.2 Available SDL metadata and device identity

Unavailable metadata is **always treated as absent** (omitted from the JSON object, rendered as
`n/a` in terminal summaries when a fixed column is shown, optionally noted in a non-fatal
`warnings` list) and must never terminate discovery or event capture. Every optional SDL query
guards against `pygame.error`, `AttributeError`, and `NotImplementedError`.

**Session environment (`session_start`):**
- `schema_version`: `1` (integer).
- `engine_version`: `harddaysengine.__version__`.
- `pygame_version`: `pygame.version.ver`.
- `sdl_version`: `[major, minor, patch]` from `pygame.get_sdl_version()`.
- `python_version`: `platform.python_version()`.
- `platform`: `platform.platform()`, plus `sys_platform` (`sys.platform`).
- `video_driver`: `pygame.display.get_driver()` when display is initialized; omitted otherwise.
- `capture_window`: boolean; optional `capture_window_note` string if fallback occurred.
- `controller_api_available`: boolean (`pygame._sdl2.controller` imported and initialized).
- `touch_api_available`: boolean (`pygame._sdl2.touch` imported).
- `sdl_env`: sorted mapping of relevant `SDL_*` environment variables currently set
  (`SDL_VIDEODRIVER`, `SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS`, `SDL_GAMECONTROLLERCONFIG`,
  `SDL_HINT_JOYSTICK_HIDAPI`, `SDL_HINT_JOYSTICK_RAWINPUT`, `SDL_HINT_XINPUT_ENABLED`,
  `SDL_HINT_DIRECTINPUT_ENABLED`, `SDL_JOYSTICK_HIDAPI`, `SDL_JOYSTICK_RAWINPUT`), omitting unset
  keys.
- `config`: active capture settings (`coalesce_ms`, `axis_epsilon`, `controller_axis_epsilon`,
  `max_records`, `raw`).

**Joystick and SDL game-controller identity (`device_discovered` / `device_removed`):**

| Field | Source on `pygame-ce >= 2.5.2` / SDL 2.x | Notes / absence rule |
|---|---|---|
| `device_kind` | `"gamepad"` (or `"touch"` for touch devices) | Always present. |
| `instance_id` | `Joystick.get_instance_id()` (`int`) | Authoritative monotonic key for the lifetime of a connection. Matches `event.instance_id` on all `JOY*` and `CONTROLLER*` events. **Never** call deprecated `Joystick.get_id()`. **Never** treat `Controller.id` as an instance ID (in `pygame-ce`, `Controller.id` stores the creation-time `device_index`, and `Controller.as_joystick()` raises `pygame.error` once an earlier device detaches and shifts indices). |
| `device_index` | Startup loop index or `*DEVICEADDED.device_index` (`int`) | Recorded on discovery only; never used to route later events. |
| `name` | `Joystick.get_name()` (`str`) | Omitted if unavailable. |
| `guid` | `Joystick.get_guid()` or `*DEVICEADDED.guid` (`str`) | Omitted if empty or unavailable. |
| `is_controller` | `pygame._sdl2.controller.is_controller(device_index)` (`bool`) | `false` when controller API is unavailable. |
| `controller_name` | `Controller.name` (`str`) | Present only when `Controller` handle opened successfully. |
| `capabilities` | `{axes, buttons, hats, balls}` from `get_numaxes/buttons/hats/balls()` | Each sub-key omitted if its query fails. |
| `power_level` | `Joystick.get_power_level()` (`str`: e.g. `"unknown"`, `"low"`, `"medium"`, `"full"`, `"wired"`) | Omitted if unavailable. |
| `controller_mapping` | Sorted `dict[str, str]` from `Controller.get_mapping()` | Present only when opened as an SDL controller; exposes exact bindings (`a`, `leftx`, `dpleft`, `crc`, `platform`, etc.) for USB vs Bluetooth comparison. |
| `initial_state` | `{axes, hats, buttons}` snapshot at open time | Axes rounded to 6 decimals, hats as `[hx, hy]`, buttons as list of currently pressed indices. Reveals resting trigger values (e.g. `-1.0`) or stuck inputs at connect. |
| `origin` | `"startup"` or `"hotplug"` | Always present on `device_discovered`. |

**Touch, keyboard, and mouse identity:**
- When `pygame._sdl2.touch` is available and reports `get_num_devices() > 0`, startup discovery
  emits `device_discovered` (`device_kind: "touch"`, `touch_id: int`, `origin: "startup"`).
- SDL2 / `pygame-ce` does not expose per-device enumeration for physical keyboards or mice;
  events use logical device identities `{"kind": "keyboard"}` and `{"kind": "mouse"}` (plus
  `which` on mouse events when supplied by SDL, e.g. touch-emulated mouse IDs).

#### 13.12.3 Startup discovery, hotplug lifecycle and event ordering

1. **Startup:** Initialize SDL event/joystick (and optional controller) subsystems, emit
   `session_start`, enumerate `0 .. pygame.joystick.get_count() - 1`, open `Joystick(idx)`, read
   `instance_id = j.get_instance_id()`, open `Controller.from_joystick(j)` when
   `is_controller(idx)` is true, retain **both** handles in an active table keyed by
   `instance_id`, and emit `device_discovered` (`origin: "startup"`). Then enumerate touch
   devices if available.
2. **Paired `*DEVICEADDED` events:** SDL2 typically queues `CONTROLLERDEVICEADDED` immediately
   before `JOYDEVICEADDED` for a controller (both on startup and on hotplug). When either arrives:
   - Open `Joystick(device_index)` only if its `instance_id` is not already in the active table.
   - If new: also open `Controller.from_joystick(j)` when `is_controller(device_index)` is true,
     retain both handles under `instance_id`, and emit `device_discovered` (`origin: "hotplug"`)
     once before recording the SDL event.
   - If already open (startup device or the second event of a `Controller`/`Joy` add pair): do
     not duplicate handles or re-emit `device_discovered`; record the SDL event in original order
     with `already_open: true` and the resolved `instance_id`.
3. **Paired `*DEVICEREMOVED` events:** SDL2 typically queues `CONTROLLERDEVICEREMOVED` followed
   by `JOYDEVICEREMOVED` for a disconnected controller. Resolve and attach cached identity
   (`name`, `guid`, `is_controller`) **before** releasing handles so both removal events identify
   the device. Release the controller handle on `CONTROLLERDEVICEREMOVED` and the joystick handle
   on `JOYDEVICEREMOVED`; emit `device_removed` once when the final handle for `instance_id` is
   closed, retaining a lightweight identity cache for any trailing events referencing that ID.
4. **Remapping (`CONTROLLERDEVICEREMAPPED`):** Re-query `Controller.get_mapping()` if the
   controller handle is still open, update the cached metadata, and emit the event with the new
   mapping.
5. **FIFO ordering:** Events are drained via `pygame.event.get()` in exact SDL queue order.
   Every emitted JSONL record receives a strictly increasing 1-based `seq` and non-decreasing
   monotonic `elapsed_ms`. Non-input audio/display housekeeping events (`AUDIODEVICEADDED`,
   `AUDIODEVICEREMOVED`, `WINDOWEXPOSED`, `VIDEOEXPOSE`, etc.) are ignored; input-relevant window
   lifecycle events (`QUIT`, `WINDOWCLOSE`, `WINDOWFOCUSGAINED`, `WINDOWFOCUSLOST`, `WINDOWENTER`,
   `WINDOWLEAVE`) are emitted under `category: "lifecycle"`.

#### 13.12.4 Normalized event categories, names and fields

Every `"event"` record contains:
`record_type: "event"`, `seq`, `elapsed_ms`, `category`, `event` (stable snake_case name),
`sdl_type` (`int`), `sdl_name` (`pygame.event.event_name(e.type)`), `device` (compact identity
object), and `fields` (normalized JSON-safe mapping; absent SDL attributes are omitted).

| Category | Stable `event` names (SDL constants) | Normalized `fields` |
|---|---|---|
| `keyboard` | `key_down` (`KEYDOWN`), `key_up` (`KEYUP`) | `key` (`int`), `key_name` (`pygame.key.name(key)`), `scancode` (`int`, if present), `mod` (`int`), `mod_names` (sorted active modifier names), `unicode` (if non-empty), `repeat` (`bool`, if present). |
| `keyboard` | `text_input` (`TEXTINPUT`), `text_editing` (`TEXTEDITING`), `keymap_changed` (`KEYMAPCHANGED`) | `text`; for editing also `start`, `length`. |
| `mouse` | `mouse_motion` (`MOUSEMOTION`) | `pos` (`[x, y]`), `rel` (`[dx, dy]`), `buttons` (`[b1, b2, b3]`), optional `touch`, `which`. |
| `mouse` | `mouse_button_down` (`MOUSEBUTTONDOWN`), `mouse_button_up` (`MOUSEBUTTONUP`) | `button` (`int`), `button_name` (`left`, `middle`, `right`, `x1`, `x2`, or `button_<n>`), `pos` (`[x, y]`), optional `clicks`, `touch`, `which`. |
| `mouse` | `mouse_wheel` (`MOUSEWHEEL`) | `x`, `y`, `flipped` (`bool`), optional `precise_x`, `precise_y`, `touch`, `which`. |
| `joystick` | `joy_device_added`, `joy_device_removed` | `device_index`, optional `guid`, `already_open` (add); `instance_id` (remove). |
| `joystick` | `joy_axis_motion` (`JOYAXISMOTION`) | `axis` (`int`), `value` (`float` in `[-1.0, 1.0]`, rounded to 6 decimals), `band` (`neg`/`center`/`pos`), optional `threshold_crossed` (`true`). |
| `joystick` | `joy_hat_motion` (`JOYHATMOTION`) | `hat` (`int`), `value` (`[hx, hy]` raw SDL tuple where `+1` is up), `direction` (`center`, `up`, `down`, `left`, `right`, `up_left`, `up_right`, `down_left`, `down_right`). |
| `joystick` | `joy_ball_motion` (`JOYBALLMOTION`) | `ball` (`int`), `rel` (`[dx, dy]`). |
| `joystick` | `joy_button_down`, `joy_button_up` | `button` (`int`). |
| `controller` | `controller_device_added`, `controller_device_removed`, `controller_device_remapped` | `device_index`, optional `guid`, `already_open` (add); `instance_id` (remove/remap); optional `mapping` (remap). |
| `controller` | `controller_axis_motion` (`CONTROLLERAXISMOTION`) | `axis` (`int`), `axis_name` (`leftx`, `lefty`, `rightx`, `righty`, `triggerleft`, `triggerright`, or `axis_<n>`), `value` (`int`, raw signed 16-bit `-32768..32767`), `normalized` (`float`, `max(-1.0, value / 32767.0)` rounded to 6 decimals), `band` (`neg`/`center`/`pos`), optional `threshold_crossed` (`true`). |
| `controller` | `controller_button_down`, `controller_button_up` | `button` (`int`), `button_name` (`a`, `b`, `x`, `y`, `back`, `guide`, `start`, `leftstick`, `rightstick`, `leftshoulder`, `rightshoulder`, `dpad_up`, `dpad_down`, `dpad_left`, `dpad_right`, `misc1`, `paddle1`..`paddle4`, `touchpad`, or `button_<n>`). |
| `controller` | `controller_touchpad_down/motion/up`, `controller_sensor_update` | `touchpad`, `finger`, `x`, `y`, `pressure`; or `sensor`, `data` (JSON-safe list). |
| `other_input` | `finger_down/motion/up`, `multi_gesture`, `dollar_gesture`, `dollar_record`, or `sdl_event_<type>` for any other unrecognized SDL input event | Sanitized JSON-safe copy of `event.dict` (`None`/`bool`/`int`/`float`/`str`, sequences as lists, mappings with string keys; other values via `repr`). Never fails on unknown event types. |
| `lifecycle` | `quit`, `window_close`, `window_focus_gained`, `window_focus_lost`, `window_enter`, `window_leave` | Optional `window` ID if present. |

#### 13.12.5 High-frequency motion and axis noise reduction

Analog sticks, resting triggers, sensors, and high-DPI mice can produce hundreds of events per
second. The diagnostic pipeline coalesces only high-frequency continuous streams while keeping
every discrete transition intact and preserving causal ordering:

- **Coalescable streams (keyed by stream tuple):**
  `("joy_axis", instance_id, axis)`, `("controller_axis", instance_id, axis)`,
  `("mouse_motion", which)`, `("finger_motion", touch_id, finger_id)`,
  `("controller_touchpad", instance_id, touchpad, finger)`, and
  `("controller_sensor", instance_id, sensor)`.
- **Discrete events (never coalesced):** all device add/remove/remap, key, text, mouse button,
  mouse wheel, joystick button/hat/ball, controller button/touchpad down/up, finger down/up,
  unknown input, and lifecycle events.
- **Causal flush invariant:** Before emitting any discrete event, every currently buffered
  coalesced stream is flushed in `(first_elapsed_ms, stream_key)` order. An axis or mouse move
  that occurred before a button press therefore always precedes that button press in both the
  terminal log and the JSONL file.
- **Axis threshold bands (matching `InputRouter.AXIS_DEADZONE = 0.5`):**
  - Raw `joy_axis_motion`: `neg` (`v <= -0.5`), `center` (`-0.5 < v < 0.5`), `pos` (`v >= 0.5`).
    Default deadband delta `axis_epsilon = 0.02`.
  - Mapped `controller_axis_motion`: `neg` (`v <= -16384`), `center` (`-16384 < v < 16384`),
    `pos` (`v >= 16384`). Default deadband delta `controller_axis_epsilon = 656`
    (`round(axis_epsilon * 32768)`).
- **Coalescing rule:**
  1. **Threshold crossing:** Whenever an axis sample changes band (enters or leaves
     `neg`/`center`/`pos`), flush any prior pending burst on that stream and emit the crossing
     sample immediately with `threshold_crossed: true`.
  2. **Within-window accumulation:** Otherwise, while a stream accumulates samples within
     `coalesce_ms` (default `50` ms) — or while an axis stays within `axis_epsilon` of its
     burst's `first_value` without crossing a threshold — fold subsequent samples into the
     stream's pending burst, updating `last_value` (or `last_pos` and summed `rel` for mouse
     motion), `min_value`, `max_value`, `last_elapsed_ms`, and `sample_count`.
  3. **Burst emission:** Flush a pending burst when its age reaches `coalesce_ms` (and for axes,
     either `|last_value - first_value| >= epsilon`, or a discrete event/shutdown triggers a flush),
     when a discrete event arrives, or on shutdown. If `sample_count == 1`, emit an ordinary
     uncoalesced `"event"` record. If `sample_count > 1`, emit an `"event"` record with
     `coalesced: true`, `sample_count`, `first_elapsed_ms`, `last_elapsed_ms`, and stream
     extrema (`first_value`, `last_value`, `min_value`, `max_value` for axes; `first_pos`,
     `last_pos`, `rel` sum for mouse motion).
  4. **Raw mode (`--raw`):** Sets `coalesce_ms = 0` and `axis_epsilon = 0.0`, emitting every
     sample individually while still respecting `--max-records`.

#### 13.12.6 Bounded JSON Lines report and live terminal view

- **JSON Lines file (`--output <path>` / `-o <path>`):**
  - UTF-8, LF (`\n`) line endings, one JSON object per line (`sort_keys=True`, `ensure_ascii=False`).
  - Flushed after every line (`file.flush()`) so interrupted runs (`Ctrl+C`, disconnect, crash)
    leave a valid, parseable partial report up to the last emitted record.
  - Record types: `"session_start"` (line 1, `seq = 1`), `"device_discovered"`, `"event"`,
    `"device_removed"`, and `"session_end"` (final line with `reason`, `total_raw_events`,
    `total_emitted_records`, `coalesced_raw_events`, `truncated`, `elapsed_ms`).
  - **Hard bound (`--max-records <N>`, default `10000`):** Must be a positive integer (`>= 1`;
    minimum `2` when emitting `session_start` + `session_end`, or `1` emits `session_end`
    immediately). Once `emitted_records == max_records - 1`, stop recording new input, emit
    `session_end` with `reason: "max_records_reached"` and `truncated: true`, and exit cleanly.
  - File-open or write errors (`OSError`) report a clear message on stderr and exit with non-zero
    status without masking the error.
- **Concise live terminal view (stdout):**
  - Printed in parallel even when `--output` is specified.
  - Stable, grep-friendly single-line summaries:
    - Header: `HardDaysEngine <ver> input diagnostics | pygame-ce <ver> | SDL <x.y.z> | <platform> | window=<on|off>`
    - Discovery: `[+<ms>ms] DEVICE+ (<origin>) id=<instance_id> "<name>" guid=<guid|n/a> ctrl=<yes|no> axes=<n> btns=<n> hats=<n> power=<level|n/a>`
    - Removal: `[+<ms>ms] DEVICE- id=<instance_id> "<name>" guid=<guid|n/a>`
    - Event: `[+<ms>ms] #<seq> <CATEGORY> <device_tag> <event> <summary>` (appending `[threshold]`
      on threshold crossings and `(x<sample_count> coalesced)` on coalesced bursts).
    - Footer: `[+<ms>ms] SESSION END reason=<reason> raw=<n> emitted=<n> truncated=<yes|no>`

#### 13.12.7 CLI options

`harddaysengine-input-diagnostics`:
`--version`, `--output` / `-o <path>`, `--no-window`, `--duration <seconds>`,
`--max-records <N>` (default `10000`), `--coalesce-ms <ms>` (default `50`),
`--axis-epsilon <float>` (default `0.02`), `--raw`.

### 13.13 Host control modes and unified keyboard layout (not original; ADR-008, ADR-015)

The host input router uses a **unified turn-following keyboard layout** across all control modes,
driven by the session's read-only `ControlTargets(primary, duel_opponent)`:

- **Active / primary knight (`targets.primary`):** `WASD` (movement), `Space` (fire and confirm),
  `Enter` (confirm), `Left Ctrl` (map status / secondary), `Tab` (end map turn / weapon switch),
  and `P` (pause, forwarded to slot 0 so `step_tick` pauses cleanly).
- **Two-human duels (`targets.duel_opponent` in `PVP_DUEL` and `Practice`):** the duel initiator
  (`knight_ids[0]`) retains `WASD + Space` (merged with its gamepad if connected) while the second
  knight (`knight_ids[1]`) uses `Arrow keys` (movement) and `Right Shift` (fire), with `P`
  forwarding pause to slot 0. Outside two-human duels, Arrow keys are unbound in gameplay (host
  overlays `F8` and `F10` accept both Arrow keys and `WASD`).
- **Overworld shortcut keys (`InputFrame.key`):** digits `1`–`9` (overlapping map destinations) and
  `Shift+Q` (quit campaign). Plain `Q`, `E`, and `Space` are not emitted as `InputFrame.key`
  shortcuts to prevent accidental presses beside `WASD` and to keep `Space` dedicated to confirm.
  `GameSession` still honors recorded `frame.key` values (`' '`, `'E'`, `'Q'`) during replay.

Gamepad routing is configured via `[input] mode` in `config.toml` or `--control-mode` on
`harddaysengine` (CLI overrides config; default `auto`):

- **`auto` (default):** resolved dynamically from the number of currently connected gamepads.
  Selects `shared-pad` whenever exactly one gamepad is connected, and `standard` when zero or
  two or more gamepads are connected, updating live as gamepads are plugged in or removed.
- **`standard` (Mode A):** static per-slot mapping of open gamepads (`0..3`) onto player slots
  `0..3` (§13.8), merged with the unified keyboard on `targets`.
- **`shared-pad` (Mode B):** pass-the-pad routing of the first open gamepad onto `targets.primary`,
  merged with the unified keyboard on `targets`.

All routing occurs before `InputFrame` emission; `sim/`, replay recordings, and state hashes
are unchanged.

### 13.14 Runtime debug state snapshots (not original; ADR-012)

To support bug reports and post-mortem debugging without exposing copyrighted Amiga disk data, the
host provides read-only runtime state snapshots triggered on demand (`F12`) or automatically on an
unhandled exception during a windowed session.

#### 13.14.1 Triggers, pre-router isolation, and atomicity

- **On-demand hotkey (`F12`):** `DebugDumpController.consume_event()` intercepts `pygame.K_F12`
  (`KEYDOWN` ignoring key-repeat, plus its matching `KEYUP`) before `CampaignMenu`,
  `WindowController`, and `InputRouter`. Pressing `F12` therefore works in every scene (including
  while `F8` campaign saves or `F10` display preview is open), never enters `InputFrame` or replay
  recordings, and never mutates `GameSession` or `state_hash()`.
- **Automatic crash dump:** `run_game_window()` wraps host execution in `except Exception as exc:`
  (excluding `KeyboardInterrupt` / `SystemExit`). When `[debug] crash_dumps` is enabled (default
  `true`), the host captures a snapshot with `trigger = "crash"` and formatted exception/traceback
  details, writes it atomically, logs the saved path to `stderr`, and re-raises the original
  exception. Any secondary failure during crash-dump creation is caught and reported to `stderr` so
  it never masks the original exception. Partial startup contexts (`session is None`, `gl_ctx is None`,
  etc.) are handled gracefully.
- **Host-only feedback:** After an `F12` capture, the host appends a short-lived caption suffix
  (3 seconds) and prints one line to `stderr`. It never mutates `GameSession.last_status`, which is
  part of campaign checkpoints.
- **Atomic file output:** Files are created lazily inside the resolved dump directory only when a
  dump is triggered:
  - `debug-dump-YYYYMMDDTHHMMSSZ-tick<N>.json` (`hotkey_f12` / `manual`)
  - `crash-dump-YYYYMMDDTHHMMSSZ-tick<N>.json` (`crash`)
  Collisions within the same second and tick append `-2`, `-3`, etc. Output is UTF-8 LF JSON
  (`indent=2`, `sort_keys=True`), written via `NamedTemporaryFile` + `os.replace`.

#### 13.14.2 Configuration and precedence

- Directory priority: `--debug-dump-dir <DIR>` > `HARDDAYSENGINE_DEBUG_DUMP_DIR` >
  `[debug] dump_dir` in `config.toml` (relative to the config file's directory) >
  `<config_dir>/debug-dumps`.
- Crash-dump toggle priority: `--crash-dumps` / `--no-crash-dumps` > `[debug] crash_dumps` in
  `config.toml` > `true`.
- Unknown keys in `[debug]` raise `ConfigError`, matching `[display]` and `[input]`.

#### 13.14.3 Strict no-ADF-data allowlist (ADR-001)

Every field written to a debug snapshot is selected through an explicit allowlist of runtime
engine telemetry and numeric/enum state (`contains_adf_data: false`). The snapshot must
**never** embed:

- raw `.adf` bytes, OFS file catalogues, or disk asset filenames (`*.ob`, `*.cel`, `*.p`, `*.piv`,
  `*.t`, `*.a`, `*.cmp`, `*.f`, `*.font`, including `Lair.arena` and `Engine.mirrored`);
- decoded strings from `mog` or `program` (`overworld.names`, `Arrival` labels, town/sheet/service/
  dice/meeting/valley/wizard/stonehenge dialogue or hover text, or `.cmp` module titles);
- decoded executable tables (`Fight.tables`, script bytecodes, hitboxes, prices, creature rules);
- raw 12-bit `$0RGB` or RGB888 disk palettes, pixel buffers, or audio PCM samples.

Disk identity is represented solely by `loaded` (`bool`), `adf_image_count` (`int`), and the
non-reversible SHA-256 digest `program_mog_sha256` (from `campaign_save.disk_signature()`).

#### 13.14.4 Schema (`schema_version: 1`)

Top-level JSON object:

| Key | Contents |
|---|---|
| `schema_version` | Integer `1`. |
| `contains_adf_data` | Always `false`. |
| `trigger` | `"hotkey_f12"`, `"crash"`, or `"manual"`. |
| `captured_at_utc` | ISO-8601 UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`). |
| `environment` | `engine_version`, `python_version`, `platform`, `sys_platform`, `pygame_version`, `sdl_version`, optional `video_driver`, optional `gl` (`vendor`, `renderer`, `version`), allowlisted `sdl_env` (§13.12.2). |
| `host` | `display` (settings, window size, refresh Hz, preview/save-menu flags, `hd_pack_configured`, `hd_active`), `pacing` (`refresh_hz`, `vsync`, `lockstep_refreshes`, `total_ticks`, `alpha_permille`), `audio` (`headless`, `mixer_initialized`, `sample_rate`, `is_music_playing`, `synth_attached`, `banks_loaded`), `input` (configured/active control mode, connected gamepad metadata via `InputRouter.connected_gamepads_info()`, `control_targets`, replay/recording flags, bounded rolling window of up to 60 recent `InputFrame` dicts), `disks` (`loaded`, `adf_image_count`, `program_mog_sha256`). |
| `session` | `null` if unavailable, else strictly numeric/enum state: `tick`, `scene` (`id`, `name`), `state_hash`, `seed`, `paused`, `players`, `selected_player_count`, `menu_cursor`, `gore_enabled`, `practice_mode`, `knight_pick`, `rng_state`, `loading_cycle`, `last_sheet_item`, `spawn_lanes_counter`, `bad_luck`, `last_defeat_mask`, `calendar_phase`, `map_key`, `sound_fade`, `palette_fx` (status flags & counters only, no colour words), `actors` (4 knights + dragon numeric fields only), `inventories` (integer counts), `overworld` (turn/day/moon/position/flags + numeric lair records without `arena`), `combat` (when active: numeric trigger, counters, active actor/job summaries, encounter AI flags — no `tables`/`mirrored`), `active_subscreen` (numeric/enum phase/pointer/wait/counter state only). |
| `crash` | Present only when `trigger == "crash"`: `exception_type`, `exception_message`, `traceback` (`list[str]`). |

---

## 14. External HD Asset Packs & GPU HD Compositor (not original; ADR-010)

This section specifies the opt-in external HD asset pack format (`assets/hd_pack.py`), the
template exporter (`harddaysengine-extract --hd-template`), and the parallel OpenGL 3.3 GPU HD
compositor (`render/hd_compositor.py`). Nothing in this section is original Amiga behaviour.

### 14.1 Architectural invariants

1. **Zero simulation impact:** `sim/`, 50 Hz PAL timing, `320×200` logical playfield coordinates,
   `collide.hit` collision boxes, PRNG draws, and replay/checkpoint state hashes are completely
   unchanged. Running an identical input stream in Classic mode, HD mode, or with live Classic ↔ HD
   toggles MUST produce byte-identical simulation state hashes on every tick.
2. **Layering (`.importlinter`):**
   - `assets/hd_pack.py` is strictly headless (imports only stdlib, `tomllib`, `PIL`, `numpy`,
     and `assets/` helpers — never `pygame` or `moderngl`).
   - `render/hd_compositor.py` and `render/shaders/hd_*` live in `render/` (never `pygame`).
   - Configuration, host toggles (`F7`/`F10`), and scene wiring live in `app/` and `cli/`.
3. **Bring-your-own-assets (BYOA, ADR-001):** Neither original Amiga assets nor upscaled/remastered derivative
   artwork may ever be committed to the repository. Packs are external user-supplied directories;
   tests use synthetic in-memory PNG packs (and `@pytest.mark.adf` tests generate temporary packs
   under pytest `tmp_path` or ignored `build/`).
4. **Render purity (ADR-005):** Rendering never advances or mutates simulation or stamp state.
   Permanent fight stamps (`draw.stamp == True`) are committed to the retained GPU background FBO
   once per `accept(draws)` call, never during repeated `render()` calls.

### 14.2 Canonical asset keys and pack directory layout

An HD pack is a local directory containing `pack.toml` at its root and optional asset override
trees keyed by **normalized lowercase disk filename including its original extension** (trimmed of
leading/trailing whitespace and case-folded, matching §1.2):

```text
<pack_root>/
├── pack.toml                           # required root manifest
├── pictures/
│   ├── <name>.png                      # e.g. highwood.piv.png, test_8.png, ch.piv.png
│   ├── <name>.mask.png                 # optional 8-bit palette-slot mask
│   ├── <name>__<variant>.png           # optional exact variant override
│   └── <name>.meta.toml                # optional per-picture metadata (mode, cycle_frames, padding)
├── arenas/
│   ├── <arena_name>.png                # e.g. fol1.t.png, gll1.t.png, swl1.t.png
│   ├── <arena_name>.mask.png           # optional 8-bit region palette mask
│   ├── <arena_name>__<variant>.png     # optional exact region variant (e.g. fol1.t__swamp.png)
│   └── <arena_name>.meta.toml          # optional per-arena metadata
└── cels/
    ├── <cel_name>/                     # e.g. kn1.ob/, troggaxe1.cel/, mi.c/, ki.cel/
    │   ├── frame_000.png               # 3-digit zero-padded frame index (000..999)
    │   ├── frame_000.mask.png          # optional 8-bit palette-slot mask
    │   └── meta.toml                   # optional per-cel and per-frame overrides
    └── <cel_name>__<variant>/          # optional exact variant cel directory (e.g. kn1.ob__red/)
        ├── frame_000.png
        └── meta.toml
```

- **Canonical key rules:**
  - Pictures: `name.strip().casefold()` (e.g., `"HighWood.PIV"` → `"highwood.piv"`, `test` sub-picture
    `8` → `"test_8"`).
  - Arenas: `arena_name.strip().casefold()` (e.g., `"fol1.t"`).
  - Cels: `cel_name.strip().casefold()` (e.g., `"KN1.ob"` → `"kn1.ob"`, `" drag.cel"` → `"drag.cel"`),
    with frames named `frame_{index:03d}.png` (optional mask `frame_{index:03d}.mask.png`).
  - Variant separator: double underscore `__` followed by a lowercase ASCII identifier
    (`[a-z0-9_-]+`). Standard runtime variant names emitted by the host are:
    - Knight classes: `blue` (kind 0), `yellow` (kind 1), `green` (kind 2), `red` (kind 3), `black`
      (duel / other class).
    - Arena regions: `glen` (`0x0`), `forest` (`0x4`), `swamp` (`0x8`), `wasteland` (`0xC`).
    - Ratmen moon variants: `moon_0`..`moon_7` (optional).
  - Path traversal (`..`, absolute paths, symlinks escaping `<pack_root>`) is rejected with
    `HdPackError`.

### 14.3 Manifest schemas (`pack.toml` and `meta.toml`)

#### 14.3.1 Root `pack.toml` (strict)

```toml
schema_version = 1
name = "My Moonstone HD Pack"          # required non-empty string
version = "1.0.0"                      # optional string, default "0.0.0"
author = "..."                         # optional string, default ""
scale = 4                              # required integer in 2..8 (HD FBO scale factor)
default_mode = "rgba"                  # optional: "indexed" | "rgba" | "masked", default "rgba"
fallback_filter = "nearest"            # optional: "nearest" | "smooth", default "nearest"
```

- Unknown keys, unsupported `schema_version` (only `1` is accepted), non-integer or out-of-range
  `scale` (must be `2 <= scale <= 8`), or invalid enum values raise `HdPackError`.
- `default_mode` applies to assets without an explicit `mode` in their `meta.toml`. When an asset
  has `default_mode = "rgba"` (or `"masked"`) and a matching `.mask.png` exists on disk, the loader
  automatically promotes that asset to `masked` unless `meta.toml` explicitly sets `mode = "rgba"`
  or `mode = "indexed"`.

#### 14.3.2 Per-asset `meta.toml` (optional, strict)

For a cel directory (`cels/<cel_name>/meta.toml`):
```toml
mode = "masked"                        # optional: "indexed" | "rgba" | "masked"
scale = 4                              # optional integer override (1..8) for this cel

[frames.0]                             # optional per-frame overrides keyed by decimal frame index
mode = "rgba"                          # optional override
scale = 4                              # optional override
padding = [0, 0, 0, 0]                 # optional [left, top, right, bottom] in HD pixels
anchor_offset = [0, 0]                 # optional [dx, dy] in HD pixels (after mirroring rules)
```

For a picture or arena (`pictures/<name>.meta.toml` or `arenas/<name>.meta.toml`):
```toml
mode = "masked"                        # optional: "indexed" | "rgba" | "masked"
scale = 4                              # optional integer override (1..8)
padding = [0, 0, 0, 0]                 # optional [left, top, right, bottom] in HD pixels
cycle_frames = [                       # optional multi-frame backdrop cycle sequence (e.g. test_8)
  "test_8__cycle_00.png",
  "test_8__cycle_01.png",
  "test_8__cycle_02.png",
  "test_8__cycle_03.png",
]
```

- **`cycle_frames` (overworld map / animated backdrops):** Each listed filename resolves relative
  to the parent directory (`pictures/` or `arenas/`), must stay inside `<pack_root>`, must exist,
  and must satisfy the same dimension rules as the base picture. During overworld rendering, the
  active frame index is `cycle_tick % len(cycle_frames)` stepped by the existing `MapColors` cycle
  counter (`MapRules.cycle_period` VBLs, §11.18) with zero extra simulation state.

### 14.4 Lookup precedence, dimension validation, and error policy

1. **Resolution priority** for `(kind, canonical_name, frame_index, variant)`:
   1. Exact variant match (`<name>__<variant>`): e.g., `cels/kn1.ob__red/frame_000.png` or
      `arenas/fol1.t__swamp.png`.
   2. Base asset match (`<name>`): e.g., `cels/kn1.ob/frame_000.png` (plus optional
      `frame_000.mask.png` if present and not overridden to `indexed`/`rgba`).
   3. `None` — clean fallback to the original 1× Amiga disk asset rendered through the live LUT.
2. **Dimension and mode validation (fail-fast `HdPackError`):**
   - Given original Amiga asset dimensions `(orig_w, orig_h)` (for pictures/arenas: `320×200`; for
     cel frames: `(frame.meta.width, frame.meta.height)`):
   - Let `[pad_l, pad_t, pad_r, pad_b]` be the declared `padding` (default `[0, 0, 0, 0]`, all `>= 0`).
   - The effective unpadded dimensions `(eff_w, eff_h) = (png_w - pad_l - pad_r, png_h - pad_t - pad_b)`
     MUST satisfy `eff_w > 0`, `eff_h > 0`, `eff_w % orig_w == 0`, `eff_h % orig_h == 0`, and
     `eff_w // orig_w == eff_h // orig_h == k` where `k` is an integer in `1..8` (and equals the
     declared per-asset/frame `scale` if one was explicitly specified).
   - If a `.mask.png` accompanies a diffuse PNG, its dimensions MUST exactly equal `(png_w, png_h)`,
     it MUST decode to a single-channel 8-bit (`L` or `P`) image, and every pixel value MUST be in
     `0..31` (values `> 31` raise `HdPackError`).
   - If `mode == "indexed"`, the PNG MUST be palettized (`mode == "P"`) or 8-bit grayscale (`L`)
     with all pixel indices in `0..31` (`0` = transparent for sprites, opaque index 0 for full
     backgrounds).
   - Malformed TOML, unreadable/corrupt PNGs, illegal paths, or dimension/mode violations raise
     `HdPackError` immediately during pack loading or `--validate-hd-pack`.
3. **Standalone validation CLI (`--validate-hd-pack <dir>`):**
   - Validates `pack.toml`, every `meta.toml`, and every PNG / `.mask.png` in `<dir>` (cross-checking
     against original ADF asset dimensions when disks are available, or checking structural/format
     validity and self-consistency when disks are absent).
   - Prints a concise summary (override counts by kind/mode, warnings for unrecognized asset names)
     and exits `0` on success or non-zero with exact file paths and `HdPackError` reasons on failure.

### 14.5 HD template exporter (`harddaysengine-extract --hd-template`)

Running `harddaysengine-extract --hd-template` (with `--output <dir>` / `--adf-dir <dir>`) exports
a ready-to-edit HD pack skeleton from the user's own `.adf` disks:

1. **Canonical file layout:** Writes `pack.toml` (`schema_version = 1`, `scale = 4`,
   `default_mode = "rgba"`, `fallback_filter = "nearest"`), `pictures/<name>.png` (including
   `test_0.png`..`test_8.png`), `arenas/<name>.png`, and `cels/<name>/frame_NNN.png` at native 1×
   dimensions so the user can batch-upscale the tree directly with Real-ESRGAN, Waifu2x, or xBRZ
   (and nearest-upscale `.mask.png` files to matching `scale×`).
2. **True runtime scene palettes (from `mog`):** Instead of using a single generic fallback palette,
   each exported cel uses its true decoded Amiga palette from the user's `mog` / scene picture:
   - Knight cels (`kn*.ob`, `he*.ob`, `blo.cel`): default knight fight palette (`assemble_fight_palette`
     with class 0 / glen region).
   - Creature cels: their decoded scene fight palette from `assets/fight_palette.py` (`FightDefs`).
   - Map / UI / town / service cels (`mi.c`, `ki.cel`, `po.cel`, `dice.cel`, `mys.cel`, `hen1.c`,
     `wi1.c`, etc.): their matching screen picture palette (`test_8`, `sheet_data`, `dice.piv`,
     `mys.piv`, `hen1.p`, `wi1.p`).
3. **Auto-generated 8-bit `.mask.png` files:**
   - **Combat knight cels (`kn*.ob`, `he*.ob`):** pixels whose original Amiga index lies in the
     knight class row (`6..8`, plus `9..11` on `he*.ob` for the second duel knight, §10.13) write
     that exact index into `.mask.png`; all other pixels write `0`.
   - **Non-combat class-recolored knight cels (`ki.cel`, `dice.cel`, `hen1.c`, `wi1.c`):** frames
     containing pixels in their decoded `mog` class-ramp slots (`ki.cel`: `28..31`, `dice.cel`
     thrower frames `>= 6`: `ramp_entry..`, `hen1.c` / `wi1.c`: `palette_entry..`) write those exact
     indices into `.mask.png` so one template knight recolors across all player classes on sheets,
     tavern dice, Stonehenge, and Wizard screens (non-knight frames without ramp pixels omit masks).
   - **Arenas (`*.t`):** pixels whose original Amiga index lies in the region palette range
     (`16..28` and low-tweak `1..4`, §10.13) write that exact index into `.mask.png`; all other
     pixels write `0`.
   - **Overworld map (`pictures/test_8.png`):** reads `MapRules` from `mog` (§11.18) and writes the
     exact original index for every pixel in `{ramp_index} | range(cycle_start, cycle_end + 1)`
     into `pictures/test_8.mask.png`; all other pixels write `0`.
4. **Per-cel `meta.toml`:** Exports original `width`, `height`, `hot_x`, `hurt_tight_box`, and
   `collide.hit` attack points as documented reference comments / metadata so artists can align
   new frames to exact combat reach.

### 14.6 GPU HD compositor (`render/hd_compositor.py`)

The GPU HD compositor runs in OpenGL 3.3 core inside `render/` and renders an entire frame into an
HD RGBA8 framebuffer `hd_frame_fbo` sized `(320 * S, 256 * S)` (playfield `320 * S × 200 * S` at
vertical offset `28 * S`, matching §13.1), where `S = pack.scale` (`2..8`):

#### 14.6.1 Three asset modes + 1× fallback shader rules

Every draw command supplies:
- `u_live_palette` (`32×1` RGBA8 texture): current tick's active 32-entry Amiga palette (including
  fades, low-health pulses, hit flashes, and map cycling).
- `u_base_palette` (`32×1` RGBA8 texture): the un-recolored template reference 32-entry palette
  matching how `--hd-template` exported the diffuse PNGs (class-0 Blue at slots `6..8`, class-4
  Black at `9..11`, base arena `picture.palette` at `1..4`/`16..28`, class-0 ramps on `ki.cel`,
  `dice.cel`, `hen1.c`, `wi1.c`). Fade/flash tinting (`u_fade_tint`, `u_flash_mix`) compares
  `live_palette` against a separate steady `fade_reference` palette (the scene's un-faded active
  palette) so unmasked RGBA pixels do not shift when knight classes or regions change.
- `u_fade_tint` (`vec3` RGB multiplier) & `u_flash_mix` (`vec4` RGB + mix factor): computed on CPU
  from `(live_palette, base_palette)` over non-black reference entries:
  - Per-channel scale `ratio_c = mean(live_c) / max(mean(base_c), eps)` clamped to `[0.0, 1.0]`
    for fades toward black.
  - When `live` brightens above `base` (e.g., white flash / lightning / low-health red pulse), an
    additive/mix term `flash_rgb = clamp(mean(max(live - base, 0)), 0, 1)` drives `mix(col, target, t)`
    smoothly across RGBA textures without crushing detail.
- **Shader paths by mode:**
  1. **`indexed` (HD PNG `0..31`):** Sample `idx = int(texel.r * 255.0 + 0.5) & 31` (`NEAREST`).
     For sprites, `idx == 0` discards; otherwise output `texelFetch(u_live_palette, ivec2(idx, 0), 0)`.
     All fades, pulses, class swaps, and cycling work identically to Classic.
  2. **`rgba` (true-color HD PNG):** Sample diffuse RGBA (`LINEAR` or `NEAREST` when 1:1 with FBO).
     Apply `u_fade_tint` and `u_flash_mix` to `rgb`; preserve `alpha` with standard
     `SRC_ALPHA, ONE_MINUS_SRC_ALPHA` blending.
  3. **`masked` (diffuse RGBA + 8-bit `.mask.png`):**
     - Sample diffuse `d = texture(u_diffuse_tex, uv)` and mask slot
       `slot = int(texture(u_mask_tex, uv).r * 255.0 + 0.5)` (`NEAREST`).
     - If `slot == 0` (unmasked): treat identically to `rgba` (apply `u_fade_tint` / `u_flash_mix`).
     - If `1 <= slot <= 31` (masked): fetch `base_col = texelFetch(u_base_palette, ivec2(slot, 0), 0).rgb`
       and `live_col = texelFetch(u_live_palette, ivec2(slot, 0), 0).rgb`. Compute perceptual
       luminance `Y(c) = dot(c, vec3(0.2126, 0.7152, 0.0722))`. Compute relative shading factor
       `shade = (Y(base_col) > 0.001) ? clamp(Y(d.rgb) / Y(base_col), 0.0, 2.0) : 1.0` and output
       `rgb = clamp(live_col * shade, 0.0, 1.0)` with diffuse `d.a`.
       Using a `0.001` guard avoids crushing dark-blue template shades (`(0, 0, 68)` / `(0, 0, 17)`),
       preserving HD lighting, anti-aliasing, and exact Classic brightness across all 5 knight
       classes, 4 arena regions, and cycling map water.
  4. **Unreplaced 1× Amiga fallback (`fallback_filter`):**
     - Upload the original 1× `uint8` indexed buffer (`0..31`) as an `R8` texture (cached by object
       identity / key).
     - `fallback_filter == "nearest"`: sample with `NEAREST` through `u_live_palette` (`idx == 0`
       transparent for sprites).
     - `fallback_filter == "smooth"`: run a single-pass edge-directed colour-smoothing lookup over
       the 3×3 / 5×5 local palette-resolved neighbourhood directly in the HD sprite fragment shader,
       respecting `idx == 0` transparency so unreplaced 1× sprites blend smoothly into HD scenes
       while keeping exact 2.5D draw order.

#### 14.6.2 Coordinates, mirroring, padding, and permanent fight stamps

- **Logical coordinate mapping:** Every draw places its unpadded logical rectangle `(orig_w, orig_h)`
  at the exact Amiga playfield origin `(x, y)` (for fights: `shift = 0 if draw.mirrored else frame.meta.hot_x`,
  `draw_x = s16(draw.x) - shift`, `draw_y = s16(draw.y)`, matching §10.17).
- **Padding & anchor offset:** If a frame declares `padding = [pad_l, pad_t, pad_r, pad_b]` and
  `anchor_offset = [off_x, off_y]` at asset scale `k`, the rendered quad expands outward by
  `(pad_l / k, pad_t / k, pad_r / k, pad_b / k)` in logical units (with `pad_l`/`pad_r` and `off_x`
  swapped horizontally when `mirrored == True`), clipped to the playfield `[0, 320] × [0, 200]`.
- **Permanent fight stamps (`hd_bg_fbo` + `hd_frame_fbo`):**
  - Each active HD fight maintains two GPU FBOs sized `(320 * S, 200 * S)`: `hd_bg_fbo` (initialized
    once from the HD or fallback arena background) and `hd_frame_fbo`.
  - On `accept(draws)` (once per simulation fight step):
    1. Any draw with `draw.stamp == True` is rendered into `hd_bg_fbo` (with its active palette/mode).
    2. `hd_bg_fbo` is blitted into `hd_frame_fbo`, followed by all `draws` in exact emitted order.
  - On `render()` (called 0, 1, or N times per tick): `hd_frame_fbo` is copied into the compositor's
    `320*S × 256*S` output FBO with `background_y_offset * S` screen-shake offset, without mutating
    either `hd_bg_fbo` or `hd_frame_fbo`.
- **GPU texture cache:** Bounded LRU cache (default cap `256` textures or `256 MiB` estimated VRAM)
  keyed by `(asset_key, variant, frame_index, fallback_flag)`. All FBOs and textures are released
  deterministically on pack switch, Classic toggle (`F7`), or renderer shutdown (verified by a
  100-toggle zero-leak GL test).

### 14.7 Scene coverage and presentation integration

- **Gameplay scenes covered in v1:**
  - `FightScene` and all `FightCanvas`-backed screens (`DiceScreen`, `StonehengeScreen`,
    `WizardScreen`).
  - Overworld map (`map_scene`: `test_8` with cycling mask or `cycle_frames`, ordered `mi.c`
    sprites, node menu panel/portraits, `Small.font` / `bold.f` text).
  - Towns (`TownScreen`: welcome message, painted town backdrops, hardware-sprite pointer with
    `+16` palette offset), shared sheets (`SheetScreen`: panels, `ki.cel` icons, `po.cel` pointer),
    services (`ServiceScreen`: healer/mystic), Valley (`ValleyScreen`), meetings (`MeetingScreen`),
    and menus / Next Day (`ch.piv`) / farewell (`message.piv`).
- **Intro & Ending fallback:** Multi-buffer `program` intro (`IntroCinematicPlayer`) and ending
  (`EndingScreen`) run on their existing Classic `320×256` canvas and present through the standard
  §13 pipeline (including user-selected pixel upscalers).
- **Presentation chain interaction (`HardDaysRenderer.present_to_framebuffer`):**
  - When HD mode is active for the current scene, `HardDaysRenderer` presents directly from the
    HD compositor's `(320*S, 256*S)` RGBA texture instead of `canvas_fbo`.
  - Pixel-art upscalers (`FilterPreset.SMOOTH`, `FilterPreset.SCALEFX`) are **bypassed** (treated
    as `faithful` scaling) so HD artwork is never double-upscaled.
  - Aspect-correct letterbox (`integer`, `sharp-bilinear`, `fit`; `square` / `pal`; `full` /
    `playfield` crop), widescreen `surround` (`off` / `blur` / `solid`), and optional `scanlines`
    and `crt` presets remain active and operate on the HD source texture.
- **Configuration, CLI, and hotkeys:**
  - Precedence for HD pack path: `--hd-pack <dir>` > `HARDDAYSENGINE_HD_PACK_DIR` >
    `[display] hd_pack_dir` in `config.toml` > `None`.
  - `[display] hd_mode` / `--hd-mode`: `"off"` | `"auto"` (default: enabled whenever a valid
    `hd_pack_dir` is configured) | `"on"` (requires a valid `hd_pack_dir`; raises `ConfigError`
    if none is configured).
  - **`F7` hotkey** and an **HD Mode row in the `F10` display preview panel** toggle Classic ↔ HD
    live when a pack is loaded. Both are consumed in `WindowController` before `InputRouter` so
    they never confirm menus or enter replay recordings.
  - **`--inspect-assets` (`harddaysengine-inspect`)** accepts `--hd-pack <dir>` and `F7` Classic ↔ HD
    toggling, drawing the scaled `collide.hit` hitbox wireframe overlay directly over the HD canvas
    for artist alignment QA.
  - **`scripts/audit_shots.py --hd-pack <dir>`** writes side-by-side Classic vs. HD contact sheets
    (with optional `--hitboxes`) under ignored `build/audit/`.

## 15. Runtime benchmarks

The repository benchmark driver runs a fresh process for each repeat and uses
`GameSession.step_tick` as its simulation timing boundary. The original-disk workload
reuses the acceptance route from §12.41. A separate disk-free workload fills the
combat VM's job pool with synthetic scripts. Presentation variants consume the same
input sequence and must reach the same final state hash. Timing and memory sampling
live outside the integer simulation. Offscreen GPU query readback occurs in a separate
pass from CPU submission timing. See [the benchmark guide](BENCHMARKING.md) for
measurement boundaries and commands.
