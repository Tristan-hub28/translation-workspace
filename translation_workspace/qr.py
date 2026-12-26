"""QR Model 2, version 2-L in byte mode for short IPv4 access URLs."""

SIZE = 25
DATA_WORDS = 34
ECC_WORDS = 10


def multiply(left, right):
    result = 0
    while right:
        if right & 1:
            result ^= left
        left <<= 1
        if left & 256:
            left ^= 0x11D
        right >>= 1
    return result


def codewords(url):
    payload = url.encode("ascii")
    if len(payload) > 32:
        raise ValueError("QR URL is longer than 32 bytes")
    bits = "0100" + f"{len(payload):08b}" + "".join(f"{byte:08b}" for byte in payload) + "0000"
    data = [int(bits[index:index + 8], 2) for index in range(0, len(bits), 8)]
    data.extend(0xEC if index % 2 == 0 else 0x11 for index in range(DATA_WORDS - len(data)))

    generator = [1]
    root = 1
    for _ in range(ECC_WORDS):
        expanded = generator + [0]
        for index, coefficient in enumerate(generator):
            expanded[index + 1] ^= multiply(coefficient, root)
        generator = expanded
        root = multiply(root, 2)
    remainder = data + [0] * ECC_WORDS
    for index in range(len(data)):
        factor = remainder[index]
        for offset, coefficient in enumerate(generator):
            remainder[index + offset] ^= multiply(factor, coefficient)
    return "".join(f"{word:08b}" for word in data + remainder[-ECC_WORDS:])


def matrix(url):
    grid = [[None] * SIZE for _ in range(SIZE)]

    def cell(x, y, black):
        if 0 <= x < SIZE and 0 <= y < SIZE:
            grid[y][x] = bool(black)

    for index in range(SIZE):
        cell(6, index, index % 2 == 0)
        cell(index, 6, index % 2 == 0)
    for x, y in ((3, 3), (SIZE - 4, 3), (3, SIZE - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                cell(x + dx, y + dy, max(abs(dx), abs(dy)) not in (2, 4))
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            cell(18 + dx, 18 + dy, max(abs(dx), abs(dy)) != 1)

    # BCH format word for correction level L and mask 0.
    format_word = 0x77C4
    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
    first += [(14 - i, 8) for i in range(9, 15)]
    second = [(SIZE - 1 - i, 8) for i in range(8)]
    second += [(8, SIZE - 15 + i) for i in range(8, 15)]
    for index, (a, b) in enumerate(zip(first, second)):
        bit = (format_word >> index) & 1
        cell(*a, bit)
        cell(*b, bit)
    cell(8, SIZE - 8, True)

    stream = iter(codewords(url))
    up = True
    right = SIZE - 1
    while right > 0:
        if right == 6:
            right = 5
        for y in (range(SIZE - 1, -1, -1) if up else range(SIZE)):
            for x in (right, right - 1):
                if grid[y][x] is None:
                    cell(x, y, (next(stream, "0") == "1") ^ ((x + y) % 2 == 0))
        up = not up
        right -= 2
    return grid
