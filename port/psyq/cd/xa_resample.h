/*	CD-XA resampler to 44.1kHz (issue #115) - see xa_resample.cpp.  */
#ifndef PORT_XA_RESAMPLE_H
#define PORT_XA_RESAMPLE_H

#include <stdint.h>

#define XA_RESAMPLE_RING	32		/* source frames of history per channel */
#define XA_RESAMPLE_PHASES	7		/* output frames per group / tap tables */

/*	One stream's filter state.  Both paths share it, as the hardware model
	does: `p` walks the ring, `sixstep` is the 37.8kHz path's countdown to
	the next group of seven (6..1) and the 18.9kHz path's phase (0..6, or
	7..9 when the next output takes a new source frame first).  */
struct XaResampler
{
	int16_t		ring[2][XA_RESAMPLE_RING];	/* [0] left, [1] right */
	uint8_t		p;
	uint8_t		sixstep;
};

void XaResample_Reset(XaResampler *rs);			/* silence, p 0, sixstep 6;
												   also between the two rates */

/*	37.8kHz (the STR movies): give it source frames one at a time.  Every
	sixth frame it writes 7 output L,R pairs to out7x2 and returns 7;
	otherwise it returns 0 and leaves out7x2 alone.  */
int XaResample_Push37800(XaResampler *rs, int16_t l, int16_t r,
						 int16_t *out7x2);

/*	18.9kHz (speech): one output frame per XaResample_Out18900 call.  Before
	each, when XaResample_Need18900 says so, hand over the next source frame
	with XaResample_Push18900 (silence if there is none) - 3 source frames
	for every 7 outputs.  */
int  XaResample_Need18900(const XaResampler *rs);
void XaResample_Push18900(XaResampler *rs, int16_t l, int16_t r);
void XaResample_Out18900(XaResampler *rs, int16_t *l, int16_t *r);

/*	the tap tables, for the tests  */
extern const int16_t g_xaTaps37800[XA_RESAMPLE_PHASES][29];
extern const int16_t g_xaTaps18900[XA_RESAMPLE_PHASES][25];

#endif
