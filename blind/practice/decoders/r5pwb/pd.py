##
## Round 5 practice protocol decoder (made up). SPDX-License-Identifier: MIT
##

import sigrokdecode as srd


class Decoder(srd.Decoder):
    api_version = 3
    id = 'r5pwb'
    name = 'PWB'
    longname = 'Pulse-width bytes (Round 5 practice)'
    desc = 'Made-up one-wire pulse-width protocol for a harness dry run.'
    license = 'mit'
    inputs = ['logic']
    outputs = []
    tags = ['Embedded/industrial']
    channels = (
        {'id': 'data', 'name': 'DATA', 'desc': 'Data line'},
    )
    options = ()
    annotations = (
        ('bit', 'Bit'),
        ('byte', 'Byte'),
        ('frame', 'Frame'),
        ('warning', 'Warning'),
    )
    annotation_rows = (
        ('bits', 'Bits', (0,)),
        ('bytes', 'Bytes', (1,)),
        ('frames', 'Frames', (2,)),
        ('warnings', 'Warnings', (3,)),
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.samplerate = None

    def metadata(self, key, value):
        if key == srd.SRD_CONF_SAMPLERATE:
            self.samplerate = value

    def start(self):
        self.out_ann = self.register(srd.OUTPUT_ANN)

    def us(self, n):
        return int(n * self.samplerate / 1e6)

    def warn(self, ss, es, text):
        self.put(ss, es, self.out_ann, [3, [text]])

    def end_frame(self, es):
        if len(self.bits) % 8:
            self.warn(self.fstart, es, 'Partial byte at end of frame')
        data = [b[2] for b in self.bytes]
        self.put(self.fstart, es, self.out_ann,
                 [2, ['FRAME ' + ' '.join('%02X' % v for v in data), 'F']])
        self.in_frame = False

    def decode(self):
        if not self.samplerate:
            raise Exception('Cannot decode without samplerate.')
        gap = self.us(100)
        self.in_frame, self.bits, self.bytes, self.fstart = False, [], [], 0
        last_fall = 0
        self.wait({0: 'l'})
        rise = None
        while True:
            if rise is None:
                if self.in_frame:
                    self.wait([{0: 'r'}, {'skip': gap}])
                    if self.matched[0]:
                        rise = self.samplenum
                    else:
                        self.end_frame(last_fall)
                        continue
                else:
                    self.wait({0: 'r'})
                    rise = self.samplenum
                if self.in_frame and rise - last_fall < self.us(5):
                    self.warn(last_fall, rise, 'Low gap too short')
            self.wait({0: 'f'})
            fall = self.samplenum
            w, ss = fall - rise, rise
            rise, last_fall = None, fall
            if w < self.us(5) or w > self.us(60):
                self.warn(ss, fall, 'Bad pulse width')
            elif w >= self.us(30):
                if self.in_frame:
                    self.warn(ss, fall, 'Start inside a frame')
                self.in_frame, self.bits, self.bytes, self.fstart = True, [], [], ss
            else:
                bit = 1 if w >= self.us(15) else 0
                if not self.in_frame:
                    self.warn(ss, fall, 'Bit outside a frame')
                    continue
                self.bits.append((ss, fall, bit))
                self.put(ss, fall, self.out_ann, [0, [str(bit)]])
                if len(self.bits) % 8 == 0:
                    eight = self.bits[-8:]
                    v = 0
                    for b in eight:
                        v = v << 1 | b[2]
                    self.bytes.append((eight[0][0], fall, v))
                    self.put(eight[0][0], fall, self.out_ann, [1, ['%02X' % v]])
