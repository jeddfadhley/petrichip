# PWB: pulse-width bytes (Round 5 practice protocol; made up)

This protocol does not exist outside this test. It is the "public spec" of the
practice protocol used to dry-run the Round 5 harness. Section numbers are for
citing.

1. **Wire.** One push-pull wire, DATA. It idles low.
2. **Pulses.** Information is carried by the width of each high pulse.
   - Start pulse: high for 40 us (+-5 us).
   - Bit 0: high for 10 us (+-2 us). Bit 1: high for 20 us (+-2 us).
   - Every high pulse is followed by low for 10 us (+-2 us) before the next
     pulse of the same frame.
3. **Frame.** A start pulse, then the data bytes, each byte as 8 bits, most
   significant bit first. A frame carries 1 to 16 bytes.
4. **End of frame.** The line stays low for at least 150 us after the last
   bit's falling edge. The next frame may begin after that.
5. **Receiver.** A receiver treats a low time of 100 us or more as the end of
   a frame, high pulses shorter than 5 us or longer than 60 us as errors, a
   high pulse of 30-60 us as a start, 15-30 us as a 1 and 5-15 us as a 0.
