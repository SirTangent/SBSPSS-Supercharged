/*	CD-XA resampler to 44.1kHz (issue #115).

	The CD-ROM controller brings decoded XA audio up to the SPU's 44.1kHz
	with a 7-phase FIR before the CD mixer sees it: 7 output frames for
	every 6 source frames at 37.8kHz, for every 3 at 18.9kHz.  The port used
	to interpolate linearly between two source frames instead, which is 0.85
	dB louder (a linear blend has a gain of exactly 1; each phase's taps here
	sum to 29669..29725 of 32768) and falls away above 4kHz where this filter
	stays flat to about 8kHz.

	Both paths follow the hardware model the port is measured against
	(DuckStation's), to the bit:

	  37.8kHz  psx-spx "XA-ADPCM zigzag interpolation": 29 taps, one table
	           per output of a group, every product shifted down 15 bits on
	           its own before the sum, the sum clamped to s16.  The model
	           counts the taps from 0 where psx-spx counts from 1, so tap 0
	           meets the ring slot about to be overwritten (the frame 32
	           back) - only three tables have a tap 0, of -1, 2 and -5.
	           Kept as the model has it, so a dump can be held to a recording
	           of the model sample for sample.
	  18.9kHz  the same coefficients as 25 taps, one table per seventh of a
	           source frame, run on the 18.9kHz frames themselves (Mednafen's
	           interpolator, which DuckStation uses for this rate); the
	           products are summed whole, then shifted and clamped.  psx-spx
	           describes the other way - every frame doubled and fed to the
	           37.8kHz filter - which has the same level and a duller top;
	           the recordings the port is held to fit this one (conv_pc.md,
	           issue #115).

	Pure state machine: no SPU or CD state, no locking - the caller owns the
	XaResampler.  spu/spu_core.cpp runs it between the CD-input ring and the
	CdMix matrix.
*/
#include <string.h>

#include "xa_resample.h"

/*	psx-spx Table1..Table7, in its layout  */
const int16_t g_xaTaps37800[XA_RESAMPLE_PHASES][29] = {
	{ 0x0000,  0x0000,  0x0000,  0x0000,  0x0000, -0x0002,  0x000A, -0x0022,
	  0x0041, -0x0054,  0x0034,  0x0009, -0x010A,  0x0400, -0x0A78,  0x234C,
	  0x6794, -0x1780,  0x0BCD, -0x0623,  0x0350, -0x016D,  0x006B,  0x000A,
	 -0x0010,  0x0011, -0x0008,  0x0003, -0x0001 },
	{ 0x0000,  0x0000,  0x0000, -0x0002,  0x0000,  0x0003, -0x0013,  0x003C,
	 -0x004B,  0x00A2, -0x00E3,  0x0132, -0x0043, -0x0267,  0x0C9D,  0x74BB,
	 -0x11B4,  0x09B8, -0x05BF,  0x0372, -0x01A8,  0x00A6, -0x001B,  0x0005,
	  0x0006, -0x0008,  0x0003, -0x0001,  0x0000 },
	{ 0x0000,  0x0000, -0x0001,  0x0003, -0x0002, -0x0005,  0x001F, -0x004A,
	  0x00B3, -0x0192,  0x02B1, -0x039E,  0x04F8, -0x05A6,  0x7939, -0x05A6,
	  0x04F8, -0x039E,  0x02B1, -0x0192,  0x00B3, -0x004A,  0x001F, -0x0005,
	 -0x0002,  0x0003, -0x0001,  0x0000,  0x0000 },
	{ 0x0000, -0x0001,  0x0003, -0x0008,  0x0006,  0x0005, -0x001B,  0x00A6,
	 -0x01A8,  0x0372, -0x05BF,  0x09B8, -0x11B4,  0x74BB,  0x0C9D, -0x0267,
	 -0x0043,  0x0132, -0x00E3,  0x00A2, -0x004B,  0x003C, -0x0013,  0x0003,
	  0x0000, -0x0002,  0x0000,  0x0000,  0x0000 },
	{-0x0001,  0x0003, -0x0008,  0x0011, -0x0010,  0x000A,  0x006B, -0x016D,
	  0x0350, -0x0623,  0x0BCD, -0x1780,  0x6794,  0x234C, -0x0A78,  0x0400,
	 -0x010A,  0x0009,  0x0034, -0x0054,  0x0041, -0x0022,  0x000A, -0x0001,
	  0x0000,  0x0001,  0x0000,  0x0000,  0x0000 },
	{ 0x0002, -0x0008,  0x0010, -0x0023,  0x002B,  0x001A, -0x00EB,  0x027B,
	 -0x0548,  0x0AFA, -0x16FA,  0x53E0,  0x3C07, -0x1249,  0x080E, -0x0347,
	  0x015B, -0x0044, -0x0017,  0x0046, -0x0023,  0x0011, -0x0005,  0x0000,
	  0x0000,  0x0000,  0x0000,  0x0000,  0x0000 },
	{-0x0005,  0x0011, -0x0023,  0x0046, -0x0017, -0x0044,  0x015B, -0x0347,
	  0x080E, -0x1249,  0x3C07,  0x53E0, -0x16FA,  0x0AFA, -0x0548,  0x027B,
	 -0x00EB,  0x001A,  0x002B, -0x0023,  0x0010, -0x0008,  0x0002,  0x0000,
	  0x0000,  0x0000,  0x0000,  0x0000,  0x0000 },
};

/*	The 18.9kHz set: row k is the filter k sevenths of a source frame on,
	oldest frame first.  The rows are the tables above cut to 25 taps (row
	0 = Table7, row 1 = Table1, ... row 6 = Table6), but for row 5, whose
	tail is the mirror of Table1's head (-0x0002, 0) where psx-spx's Table5
	has (-0x0001, 0, 0x0001).  */
const int16_t g_xaTaps18900[XA_RESAMPLE_PHASES][25] = {
	{ 0x0000, -0x0005,  0x0011, -0x0023,  0x0046, -0x0017, -0x0044,  0x015B,
	 -0x0347,  0x080E, -0x1249,  0x3C07,  0x53E0, -0x16FA,  0x0AFA, -0x0548,
	  0x027B, -0x00EB,  0x001A,  0x002B, -0x0023,  0x0010, -0x0008,  0x0002,
	  0x0000 },
	{ 0x0000, -0x0002,  0x000A, -0x0022,  0x0041, -0x0054,  0x0034,  0x0009,
	 -0x010A,  0x0400, -0x0A78,  0x234C,  0x6794, -0x1780,  0x0BCD, -0x0623,
	  0x0350, -0x016D,  0x006B,  0x000A, -0x0010,  0x0011, -0x0008,  0x0003,
	 -0x0001 },
	{-0x0002,  0x0000,  0x0003, -0x0013,  0x003C, -0x004B,  0x00A2, -0x00E3,
	  0x0132, -0x0043, -0x0267,  0x0C9D,  0x74BB, -0x11B4,  0x09B8, -0x05BF,
	  0x0372, -0x01A8,  0x00A6, -0x001B,  0x0005,  0x0006, -0x0008,  0x0003,
	 -0x0001 },
	{-0x0001,  0x0003, -0x0002, -0x0005,  0x001F, -0x004A,  0x00B3, -0x0192,
	  0x02B1, -0x039E,  0x04F8, -0x05A6,  0x7939, -0x05A6,  0x04F8, -0x039E,
	  0x02B1, -0x0192,  0x00B3, -0x004A,  0x001F, -0x0005, -0x0002,  0x0003,
	 -0x0001 },
	{-0x0001,  0x0003, -0x0008,  0x0006,  0x0005, -0x001B,  0x00A6, -0x01A8,
	  0x0372, -0x05BF,  0x09B8, -0x11B4,  0x74BB,  0x0C9D, -0x0267, -0x0043,
	  0x0132, -0x00E3,  0x00A2, -0x004B,  0x003C, -0x0013,  0x0003,  0x0000,
	 -0x0002 },
	{-0x0001,  0x0003, -0x0008,  0x0011, -0x0010,  0x000A,  0x006B, -0x016D,
	  0x0350, -0x0623,  0x0BCD, -0x1780,  0x6794,  0x234C, -0x0A78,  0x0400,
	 -0x010A,  0x0009,  0x0034, -0x0054,  0x0041, -0x0022,  0x000A, -0x0002,
	  0x0000 },
	{ 0x0000,  0x0002, -0x0008,  0x0010, -0x0023,  0x002B,  0x001A, -0x00EB,
	  0x027B, -0x0548,  0x0AFA, -0x16FA,  0x53E0,  0x3C07, -0x1249,  0x080E,
	 -0x0347,  0x015B, -0x0044, -0x0017,  0x0046, -0x0023,  0x0011, -0x0005,
	  0x0000 },
};

namespace
{
const unsigned kMask = XA_RESAMPLE_RING - 1;

inline int16_t sat16(int s)
{
	return (int16_t)(s > 32767 ? 32767 : s < -32768 ? -32768 : s);
}

/*	37.8kHz: tap i meets the frame i back from the write position `p` - tap
	1 the newest, tap 0 the slot `p` itself (see the file header).  Each
	product loses its low 15 bits before the sum, as on the hardware.  */
inline int16_t zigzag(const int16_t *ring, const int16_t *taps, unsigned p)
{
	int sum = 0;
	for (unsigned i = 0; i < 29; i++)
		sum += ((int)ring[(p - i) & kMask] * taps[i]) >> 15;
	return sat16(sum);
}

/*	18.9kHz: the 25 frames before the newest (`p`), oldest first.  The sum
	stays inside 32 bits: the taps' magnitudes total under 52,000.  */
inline int16_t direct(const int16_t *ring, const int16_t *taps, unsigned p)
{
	int sum = 0;
	for (unsigned i = 0; i < 25; i++)
		sum += (int)ring[(p - 25 + i) & kMask] * taps[i];
	return sat16(sum >> 15);
}
}	/* namespace */

void XaResample_Reset(XaResampler *rs)
{
	memset(rs, 0, sizeof(*rs));
	rs->sixstep = 6;
}

int XaResample_Push37800(XaResampler *rs, int16_t l, int16_t r,
						 int16_t *out7x2)
{
	rs->ring[0][rs->p] = l;
	rs->ring[1][rs->p] = r;
	rs->p = (uint8_t)((rs->p + 1) & kMask);
	/*	the countdown is only 6..1 here: a stream that changes rate starts
		from XaResample_Reset (the 18.9kHz path leaves 0..9)  */
	if (--rs->sixstep != 0)
		return 0;
	rs->sixstep = 6;
	for (int j = 0; j < XA_RESAMPLE_PHASES; j++)
	{
		out7x2[j * 2 + 0] = zigzag(rs->ring[0], g_xaTaps37800[j], rs->p);
		out7x2[j * 2 + 1] = zigzag(rs->ring[1], g_xaTaps37800[j], rs->p);
	}
	return XA_RESAMPLE_PHASES;
}

int XaResample_Need18900(const XaResampler *rs)
{
	return rs->sixstep >= XA_RESAMPLE_PHASES;
}

void XaResample_Push18900(XaResampler *rs, int16_t l, int16_t r)
{
	rs->sixstep = (uint8_t)(rs->sixstep - XA_RESAMPLE_PHASES);
	rs->p = (uint8_t)((rs->p + 1) & kMask);
	rs->ring[0][rs->p] = l;
	rs->ring[1][rs->p] = r;
}

void XaResample_Out18900(XaResampler *rs, int16_t *l, int16_t *r)
{
	const int16_t *taps = g_xaTaps18900[rs->sixstep % XA_RESAMPLE_PHASES];
	*l = direct(rs->ring[0], taps, rs->p);
	*r = direct(rs->ring[1], taps, rs->p);
	rs->sixstep = (uint8_t)(rs->sixstep + 3);
}
