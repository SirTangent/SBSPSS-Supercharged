/*	Unit tests for the M6 XA path: the XA-ADPCM sector decoder
	(port/psyq/cd/xa_adpcm.cpp), the streaming engine (xa_stream.cpp)
	driven through the libcd surface exactly as cdxa.cpp drives it over a
	synthetic TRACK1.IXA, and the SPU CD-input mix slice.

	Decoder oracles, three layers:
	  1. hand-checked basics: an all-zero sector decodes to silence;
	     filter-0 blocks are exactly the sign-extended nibble >> shift.
	  2. cross-oracle vs the golden-tested SPU ADPCM decoder: the per-sample
	     arithmetic is the same recurrence, only the bit layout differs - so
	     an XA group carrying the same nibble stream and params as a chain
	     of SPU blocks must decode identically, history and all.
	  3. real data: 4 consecutive channel-1 sectors extracted from
	     Track1.Ixa (xa_fixture_sectors.bin) against ffmpeg's adpcm_xa
	     decode (xa_fixture_golden.pcm).  Regenerate both from the repo
	     root with `py port/tests/make_xa_fixture.py` (wraps the sectors as
	     RIFF CDXA, ffmpeg -i fixture.xa -f s16le xa_fixture_golden.pcm).
	     Layer 3 needs the repo root as cwd; without its fixtures it is a
	     skip - exit 77, or a failure under SBSP_TEST_STRICT
	     (tests/test_skip.h) - never a pass.

	The resampler to 44.1kHz (port/psyq/cd/xa_resample.cpp, issue #115):
	closed-form impulse and clamp pins for both rates, and the two decoded
	fixtures above resampled against a second implementation in Python
	(xa_resample_golden.pcm, xa_stereo_resample_golden.pcm; regenerate with
	`py port/tests/make_xa_resample_golden.py`).  The mix-slice tests then
	hold Spu_RenderFrames to that unit, frame for frame, through the CdMix
	matrix, its 16-bit saturation, the CD volume and the master volume.
*/
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <direct.h>

#include <sys/types.h>
#include <libcd.h>

#include "cd/xa_adpcm.h"
#include "cd/xa_resample.h"
#include "cd/xa_stream.h"
#include "spu/spu_core.h"
#include "test_skip.h"

static int g_skipped;		/* real-data layers whose fixtures were absent */

extern "C" void Port_CdRebuildDirForTest(void);

static int g_failures;

static void check(bool ok, const char *what)
{
	if (!ok)
	{
		std::printf("FAIL: %s\n", what);
		g_failures++;
	}
}

/*	build one 128-byte XA sound group: params[8] and, per block, 28 nibbles  */
static void buildGroup(uint8_t *g, const uint8_t params[8],
					   const uint8_t nibbles[8][28])
{
	memset(g, 0, 128);
	for (int b = 0; b < 8; b++)
	{
		g[b < 4 ? b : b + 4] = params[b];		/* + the duplicate copies */
		g[(b < 4 ? b : b + 4) + 4] = params[b];
		for (int i = 0; i < 28; i++)
			g[16 + i * 4 + (b >> 1)] |= (uint8_t)(nibbles[b][i] << ((b & 1) * 4));
	}
}

/*****************************************************************************/
/*	Stream engine over a synthetic disc.

	xa_test_tmp/TRACK1.IXA: 3 groups of 32 raw 2336-byte sectors, laid out
	like the real disc (sector%32 == channel):
	  slot 0          all-zero sector (data -> delivered, Track==0)
	  slot 1          groups 0-1: chan-1 audio, every sample 0x7000
	                  group  2:   chan-1 TERMINATOR (ID 352, Track 1)
	  slot 2          group  1:   chan-2 terminator (delivered, ignored)
	                  groups 0,2: chan-2 audio, every sample -0x7000
	  slots 3-31      audio for chan==slot (the filter must discard them)

	Driven through CdReadyCallback + CdlSetmode/Setfilter/ReadS + pumped
	Port_CdVblank(60), i.e. exactly cdxa.cpp's shape, with the callback
	mimicking XACDReadyCallback: CdGetSector(8 words), test word 3, and
	CdlPause when its own channel's terminator arrives (mid-burst).  */

static int		g_cbDataReady;
static int		g_cbTrack0;
static int		g_cbLastTermTrack = -1;
static uint32_t	g_cbTermWord;
static int		g_cbWatchChan = 1;

static void testReadyCb(u_char intr, u_char *result)
{
	(void)result;
	if (intr != CdlDataReady)
		return;
	uint32_t buf[8];
	CdGetSector(buf, 8);
	g_cbDataReady++;

	unsigned id    = buf[3] & 0xFFFF;
	unsigned track = ((buf[3] >> 16) >> 10) & 31;
	if (id == 0 && track == 0)
		g_cbTrack0++;
	if (id == 352)
	{
		g_cbLastTermTrack = (int)track;
		if ((int)track == g_cbWatchChan)
		{
			g_cbTermWord = buf[3];
			CdControlF(CdlPause, 0);	/* the game's end-of-stream move */
		}
	}
}

static void writeAudioSector(FILE *f, int chan, uint8_t nibble)
{
	uint8_t sec[2336];
	memset(sec, 0, sizeof(sec));
	sec[0] = 1; sec[1] = (uint8_t)chan; sec[2] = 0x64; sec[3] = 0x04;
	memcpy(sec + 4, sec, 4);			/* duplicated subheader */
	/*	params 0 (filter 0, shift 0), data = nibble in both positions of
		every byte -> every sample of every block is nibble<<12  */
	for (int grp = 0; grp < 18; grp++)
		memset(sec + 8 + grp * 128 + 16, nibble | (nibble << 4), 112);
	fwrite(sec, 1, sizeof(sec), f);
}

static void writeTerminatorSector(FILE *f, int chan)
{
	uint8_t sec[2336];
	memset(sec, 0, sizeof(sec));
	sec[0] = 0; sec[1] = (uint8_t)chan; sec[2] = 0x48; sec[3] = 0;
	memcpy(sec + 4, sec, 4);
	sec[8] = 0x60; sec[9] = 0x01;		/* ID 352 */
	unsigned track = 0x8000u | ((unsigned)chan << 10);
	sec[10] = (uint8_t)track;
	sec[11] = (uint8_t)(track >> 8);
	fwrite(sec, 1, sizeof(sec), f);
}

static void writeZeroSector(FILE *f)
{
	uint8_t sec[2336];
	memset(sec, 0, sizeof(sec));
	fwrite(sec, 1, sizeof(sec), f);
}

static int readSAt(long lba)
{
	CdlLOC loc;
	CdIntToPos((int)lba, &loc);
	return CdControlF(CdlReadS, (u_char *)&loc);
}

static void streamEngineTests(void)
{
	_mkdir("xa_test_tmp");
	FILE *f = fopen("xa_test_tmp\\TRACK1.IXA", "wb");
	check(f != NULL, "synthetic disc created");
	if (!f)
		return;
	for (int s = 0; s < 96; s++)
	{
		int g = s / 32, m = s % 32;
		if (m == 0)
			writeZeroSector(f);
		else if (m == 1)
			g < 2 ? writeAudioSector(f, 1, 0x7) : writeTerminatorSector(f, 1);
		else if (m == 2)
			g == 1 ? writeTerminatorSector(f, 2) : writeAudioSector(f, 2, 0x9);
		else
			writeAudioSector(f, m, 0x5);
	}
	fclose(f);

	_putenv("SBSP_DATA_DIR=xa_test_tmp");
	Port_CdRebuildDirForTest();
	XaStream_ResetForTest();
	Spu_CdInClear();

	CdlFILE cf;
	check(CdSearchFile(&cf, (char *)"\\TRACK1.IXA;1") != NULL, "track in the virtual dir");
	long track1 = CdPosToInt(&cf.pos);
	check(cf.size == 96L * 2336, "virtual dir sees 96 raw sectors");

	CdReadyCallback((CdlCB)testReadyCb);
	u_char mode = 0xE8;					/* Speed|RT|SF|Size1, as cdxa.cpp */
	CdControlB(CdlSetmode, &mode, 0);
	u_char filt[4] = { 1, 1, 0, 0 };	/* file 1, chan 1 */
	CdControlF(CdlSetfilter, filt);

	/*	-------- cadence: 2.5 sectors per 60Hz vblank  */
	g_cbDataReady = g_cbTrack0 = 0;
	check(readSAt(track1) == 1, "CdlReadS accepted");
	for (int v = 0; v < 4; v++)
		Port_CdVblank(60);				/* 10 sectors: 0..9 */
	check(Spu_CdInCount() == XA_PREROLL_FRAMES + XA_SECTOR_SAMPLES,
		  "4 vblanks: pre-roll + exactly one audio sector (2.5 sectors/vblank)");
	check(g_cbDataReady == 1 && g_cbTrack0 == 1,
		  "4 vblanks: one Track==0 data delivery (slot 0)");
	for (int v = 4; v < 13; v++)
		Port_CdVblank(60);				/* 32 sectors: 0..31 */
	check(Spu_CdInCount() == XA_PREROLL_FRAMES + XA_SECTOR_SAMPLES,
		  "13 vblanks: still one audio sector (31.5 < 33 delivered)");
	for (int v = 13; v < 14; v++)
		Port_CdVblank(60);				/* 35 sectors: 0..34 */
	check(Spu_CdInCount() == XA_PREROLL_FRAMES + 2 * XA_SECTOR_SAMPLES,
		  "14 vblanks: the group-1 chan-1 sector landed, no second pre-roll");
	check(g_cbLastTermTrack == 2, "chan-2 terminator delivered and seen");
	check(g_cbDataReady == 3, "zero sectors + other-channel terminator delivered");

	/*	-------- end of stream: own terminator pauses mid-burst  */
	for (int v = 14; v < 30; v++)
		Port_CdVblank(60);
	check(g_cbTermWord == 0x84000160u,
		  "own terminator word3 = ID 352 + chan 1 in Track bits 10-14");
	check(g_cbDataReady == 5, "delivery stopped at the pause (3 zeros + 2 terms)");
	check(Spu_CdInCount() == 0, "pause cleared the CD-input ring");
	int before = g_cbDataReady;
	for (int v = 0; v < 10; v++)
		Port_CdVblank(60);
	check(g_cbDataReady == before, "paused stream delivers nothing");

	/*	-------- Resume shape: ReadS at a later position  */
	g_cbTrack0 = 0;
	check(readSAt(track1 + 32) == 1, "resume ReadS accepted");
	for (int v = 0; v < 2; v++)
		Port_CdVblank(60);				/* 5 sectors: 32..36 */
	check(Spu_CdInCount() == XA_PREROLL_FRAMES + XA_SECTOR_SAMPLES,
		  "resume: pre-roll again, then group-1 audio from the new position");
	check(g_cbTrack0 == 1, "resume: slot-0 zero sector delivered");
	CdControlF(CdlPause, 0);

	/*	-------- FMV shape: a cleared callback holds the stream in place  */
	CdReadyCallback(NULL);
	check(readSAt(track1) == 1, "ReadS with no callback accepted");
	for (int v = 0; v < 10; v++)
		Port_CdVblank(60);
	check(Spu_CdInCount() == 0, "held stream decodes nothing");
	CdReadyCallback((CdlCB)testReadyCb);
	before = g_cbDataReady;
	for (int v = 0; v < 4; v++)
		Port_CdVblank(60);
	check(Spu_CdInCount() == XA_PREROLL_FRAMES + XA_SECTOR_SAMPLES &&
		  g_cbDataReady == before + 1,
		  "re-registered callback resumes from the held position");
	CdControlF(CdlPause, 0);
	CdReadyCallback(NULL);

	/*	the virtual disc holds TRACK1.IXA open - rebuild against an empty
		dir to release the handle, or the remove below silently fails and
		leaves xa_test_tmp behind  */
	_putenv("SBSP_DATA_DIR=xa_test_tmp\\gone");
	Port_CdRebuildDirForTest();
	XaStream_ResetForTest();
	remove("xa_test_tmp\\TRACK1.IXA");
	check(_rmdir("xa_test_tmp") == 0, "synthetic disc cleaned up");
}

/*****************************************************************************/
/*	No gap mid-line (issue #59).  xa_test_gap/TRACK1.IXA: 6 groups, slot 0
	a zero data sector, slots 1-31 audio for chan==slot, every sample
	0x3000.  For every channel, at 60Hz (735 frames per vblank) and 50Hz
	(882), the dump path's order - Port_CdVblank, then that vblank's frames
	rendered - must produce one unbroken run of output as long as the six
	sectors: a sector quantized to a vblank lands up to one vblank late,
	and without the pre-roll the ring ran dry before it on most interleave
	slots (a 63-sample click at 60Hz, 126 at 50Hz).  The run is measured at
	half the line's level: the resampler's filter rings through zero for a
	few frames either side of a line, and a dry ring dips to zero.  */
static void noGapTest(void)
{
	_mkdir("xa_test_gap");
	FILE *f = fopen("xa_test_gap\\TRACK1.IXA", "wb");
	check(f != NULL, "gap disc created");
	if (!f)
		return;
	for (int s = 0; s < 6 * 32; s++)
	{
		if (s % 32 == 0)
			writeZeroSector(f);
		else
			writeAudioSector(f, s % 32, 0x3);
	}
	fclose(f);

	_putenv("SBSP_DATA_DIR=xa_test_gap");
	Port_CdRebuildDirForTest();
	XaStream_ResetForTest();
	CdlFILE cf;
	check(CdSearchFile(&cf, (char *)"\\TRACK1.IXA;1") != NULL, "gap disc in the virtual dir");
	long track1 = CdPosToInt(&cf.pos);

	Spu_Lock();
	memset(g_spuVoice, 0, sizeof(SpuVoiceState) * SPU_NVOICES);
	g_spuMasterVolL = g_spuMasterVolR = 0x3FFF;
	g_spuCdVolL = g_spuCdVolR = 0x7FFF;
	g_spuCdMixOn = 1;
	Spu_Unlock();
	Spu_SetCdAtv(128, 0, 0, 128);
	CdReadyCallback((CdlCB)testReadyCb);
	u_char mode = 0xE8;
	CdControlB(CdlSetmode, &mode, 0);

	const int lineFrames = 6 * XA_SECTOR_SAMPLES * 44100 / 18900;	/* 56448 */
	static int16_t out[120 * 882 * 2];
	int badRuns = 0;
	const int rates[2] = { 60, 50 };
	for (int r = 0; r < 2; r++)
	{
		int hz = rates[r], per = 44100 / hz;
		for (int chan = 1; chan < 32; chan++)
		{
			Spu_CdInClear();
			u_char filt[4] = { 1, (u_char)chan, 0, 0 };
			CdControlF(CdlSetfilter, filt);
			readSAt(track1);
			/*	deliver up to the channel's last audio sector (never past the
				disc's end), then keep rendering until the ring has drained  */
			int lastSector = 5 * 32 + chan, n = 0;
			for (int v = 0; v < 120; v++)
			{
				if ((v * 150) / hz < lastSector + 1)
					Port_CdVblank(hz);
				Spu_RenderFrames(out + n * 2, per);
				n += per;
			}
			CdControlF(CdlPause, 0);

			const int kHalf = 5568;		/* half of 0x3000 at the filter's 0.906 */
			int first = -1, last = -1, zeros = 0;
			for (int i = 0; i < n; i++)
				if (out[i * 2] > kHalf)
				{
					if (first < 0)
						first = i;
					last = i;
				}
			for (int i = first; first >= 0 && i <= last; i++)
				if (out[i * 2] <= kHalf)
					zeros++;
			/*	the filter is symmetric, so the line's two edges cross half
				level the sectors' length apart, give or take a source sample  */
			if (first < 0 || zeros || last - first + 1 < lineFrames - 3)
			{
				if (badRuns < 4)
					std::printf("  (chan %d at %dHz: %d frames under half level mid-line, run %d "
								"of %d)\n", chan, hz, zeros,
								first < 0 ? 0 : last - first + 1, lineFrames);
				badRuns++;
			}
		}
	}
	check(badRuns == 0, "XA pre-roll: no gap mid-line on any slot, 60Hz or 50Hz");
	if (badRuns)
		std::printf("  (%d of 62 channel/rate runs broken)\n", badRuns);

	Spu_Lock();
	g_spuCdMixOn = 0;
	g_spuCdVolL = g_spuCdVolR = 0;
	Spu_Unlock();
	CdReadyCallback(NULL);
	_putenv("SBSP_DATA_DIR=xa_test_gap\\gone");
	Port_CdRebuildDirForTest();
	XaStream_ResetForTest();
	remove("xa_test_gap\\TRACK1.IXA");
	check(_rmdir("xa_test_gap") == 0, "gap disc cleaned up");
}

/*****************************************************************************/
/*	What Spu_RenderFrames must make of one resampled CD frame while no voice
	plays: the CdMix matrix with each product shifted on its own, the sum
	saturated to 16 bits, the CD volume, the master volume (issue #115).  */
static int cdExpect(int sL, int sR, const uint8_t atv[4], int cdVol, int right)
{
	int cd = ((sL * atv[right ? 1 : 0]) >> 7) + ((sR * atv[right ? 3 : 2]) >> 7);
	if (cd > 32767)
		cd = 32767;
	if (cd < -32768)
		cd = -32768;
	return (((cd * cdVol) >> 15) * 0x3FFF) >> 14;
}

static void cdSliceSetup(const uint8_t atv[4], int cdVol)
{
	Spu_Lock();
	memset(g_spuVoice, 0, sizeof(SpuVoiceState) * SPU_NVOICES);
	g_spuMasterVolL = g_spuMasterVolR = 0x3FFF;
	g_spuCdVolL = g_spuCdVolR = (int16_t)cdVol;
	g_spuCdMixOn = 1;
	Spu_Unlock();
	Spu_SetCdAtv(atv[0], atv[1], atv[2], atv[3]);
	Spu_CdInClear();
}

static void cdSliceDone(void)
{
	Spu_Lock();
	memset(g_spuVoice, 0, sizeof(SpuVoiceState) * SPU_NVOICES);
	g_spuCdMixOn = 0;
	g_spuCdVolL = g_spuCdVolR = 0;
	Spu_Unlock();
	Spu_CdInClear();
}

/*	Push `mono` (18.9kHz) into a cleared ring and render nOut frames into
	`out`.  Every frame must be what the resampler unit - run here in step
	with the mixer's own, from the same reset, on the same frames and then
	silence - makes of it, through cdExpect.  Returns the first frame that
	differs, or -1.  */
static int monoSliceDiff(const int16_t *mono, int nSrc, int16_t *out, int nOut,
						 const uint8_t atv[4], int cdVol)
{
	cdSliceSetup(atv, cdVol);
	Spu_CdInPush(mono, nSrc);
	Spu_RenderFrames(out, nOut);

	XaResampler ref;
	XaResample_Reset(&ref);
	int at = 0;
	for (int n = 0; n < nOut; n++)
	{
		if (XaResample_Need18900(&ref))
		{
			int16_t s = at < nSrc ? mono[at] : 0;
			at++;
			XaResample_Push18900(&ref, s, s);
		}
		int16_t l, r;
		XaResample_Out18900(&ref, &l, &r);
		if (out[n * 2 + 0] != cdExpect(l, r, atv, cdVol, 0) ||
			out[n * 2 + 1] != cdExpect(l, r, atv, cdVol, 1))
			return n;
	}
	return -1;
}

static const uint8_t kAtvIdentity[4] = { 128, 0, 0, 128 };	/* L->L, R->R */
static const uint8_t kAtvCross[4]    = { 0, 128, 128, 0 };	/* L->R, R->L */
static const uint8_t kAtvGame[4]     = { 127, 127, 127, 127 };	/* sound.cpp */

/*	The Spu_RenderFrames CD slice: a constant pushed into the ring must come
	out, from the first frame, as exactly master(cdvol(atv(resampled)))
	with the mixer's integer arithmetic - 0.85 dB under what went in, the
	filter's own gain - and mix-off must consume without contributing.  */
static void mixSliceTest(void)
{
	const int16_t kIn = 2000;
	static int16_t mono[XA_SECTOR_SAMPLES];
	for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
		mono[i] = kIn;

	static int16_t outBuf[640 * 2];
	int bad = monoSliceDiff(mono, XA_SECTOR_SAMPLES, outBuf, 640,
							kAtvIdentity, 0x7FFF);
	check(bad < 0, "CD slice: constant in -> resampler/atv/cdvol/master out");
	if (bad >= 0)
		std::printf("  (first differing frame %d: %d,%d)\n", bad,
					outBuf[bad * 2], outBuf[bad * 2 + 1]);
	/*	once the filter is full: 2000 * (29669..29725) >> 15 = 1810..1814,
		less one each for the two volume steps  */
	bool level = true;
	for (int i = 128; i < 640 && level; i++)
		level = outBuf[i * 2] >= 1808 && outBuf[i * 2] <= 1812 &&
				outBuf[i * 2 + 1] == outBuf[i * 2];
	check(level, "CD slice: a constant settles 0.85 dB under its level");

	Spu_Lock();
	g_spuCdMixOn = 0;
	Spu_Unlock();
	unsigned occBefore = Spu_CdInCount();
	Spu_RenderFrames(outBuf, 512);
	bool silent = true;
	for (int i = 0; i < 512 && silent; i++)
		silent = outBuf[i * 2] == 0 && outBuf[i * 2 + 1] == 0;
	check(silent, "CD slice: mix-off contributes nothing");
	check(Spu_CdInCount() < occBefore,
		  "CD slice: mix-off still consumes the ring (no back-up)");

	cdSliceDone();
}

/*****************************************************************************/
/*	Full-swing CD input: alternating +-30000, the hardest signal the ring
	can hold.  The mixer must follow the resampler unit exactly through it -
	the filter's sums stay inside 32 bits and its output inside 16 (the
	unit's own clamp pins are in resamplerTests), so nothing wraps onto the
	opposite rail the way the old linear blend's 32-bit product once did.  */
static void cdSwingTest(void)
{
	static int16_t mono[XA_SECTOR_SAMPLES];
	for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
		mono[i] = (i & 1) ? -30000 : 30000;

	static int16_t outBuf[4096 * 2];	/* ~1756 of the 4032 source frames */
	int bad = monoSliceDiff(mono, XA_SECTOR_SAMPLES, outBuf, 4096,
							kAtvIdentity, 0x7FFF);
	check(bad < 0, "CD slice: full-swing input follows the resampler, no wrap");
	if (bad >= 0)
		std::printf("  (first differing frame %d: %d,%d)\n", bad,
					outBuf[bad * 2], outBuf[bad * 2 + 1]);
	/*	and it does reach the rail: on the phase that sits on a source
		frame the taps' alternating signs line up with the input's (about
		41,000 of 32,768), so the filter's own clamp is at work here  */
	int worst = 0;
	for (int i = 128 * 2; i < 4096 * 2; i++)
	{
		int a = outBuf[i] < 0 ? -outBuf[i] : outBuf[i];
		if (a > worst)
			worst = a;
	}
	check(worst == 32766, "CD slice: full-swing input peaks on the clamp (32767 less the two volume steps)");
	if (worst != 32766)
		std::printf("  (peak |out| %d)\n", worst);

	cdSliceDone();
}

/*****************************************************************************/
/*	The CD mixer saturates (issue #115).  The game sets all four CdMix
	volumes to 127, so mono speech reaches the mixer's output at about
	twice its level: 30000 in is ~27190 after the filter and 53,960 after
	the matrix.  The CD-ROM hands the SPU 16 bits, so that is 32767 THERE -
	before the CD volume and before any voice is added:

	  speech, CD volume 0x7FFF:  32767 -> 32766 -> master 32764
	  movies, CD volume 32000:   32767 -> 31999 -> master 31997
	                            -32768 -> -32000 -> master -31999

	(the levels the PlayStation's movie sound flattens at).  Without the
	saturation the doubled sample would run on to the final clamp and every
	one of these would be +32765 / -32766, and a voice playing under the
	line would be clipped away with it; here it still moves the output.  */
static void cdSaturationTest(void)
{
	static int16_t mono[XA_SECTOR_SAMPLES];
	static int16_t out[640 * 2];
	const struct { int16_t in; int cdVol; int expect; const char *what; } kCases[] = {
		{  30000, 0x7FFF,  32764, "CD mixer: doubled speech saturates to 32767 before the CD volume" },
		{  30000, 32000,   31997, "CD mixer: movie sound flattens at +31997" },
		{ -30000, 32000,  -31999, "CD mixer: movie sound flattens at -31999" },
	};
	for (unsigned c = 0; c < sizeof(kCases) / sizeof(kCases[0]); c++)
	{
		for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
			mono[i] = kCases[c].in;
		int bad = monoSliceDiff(mono, XA_SECTOR_SAMPLES, out, 640,
								kAtvGame, kCases[c].cdVol);
		bool flat = bad < 0;
		for (int i = 128; i < 640 && flat; i++)
			flat = out[i * 2] == kCases[c].expect && out[i * 2 + 1] == kCases[c].expect;
		check(flat, kCases[c].what);
		if (!flat)
			std::printf("  (first differing frame %d; frame 300 is %d,%d)\n",
						bad, out[300 * 2], out[300 * 2 + 1]);
	}

	/*	A voice under a flattened movie line.  One looping block of 0x1000
		samples at a quarter volume, measured alone first.  */
	cdSliceSetup(kAtvGame, 32000);
	Spu_Lock();
	g_spuCdMixOn = 0;
	memset(&g_spuRam[0x1000], 0x11, 16);			/* every nibble 1 */
	g_spuRam[0x1000] = 0x00;						/* filter 0, shift 0 */
	g_spuRam[0x1001] = SPU_ADPCM_LOOP_END | SPU_ADPCM_LOOP_REPEAT |
					   SPU_ADPCM_LOOP_START;
	g_spuVoice[0].startAddr = 0x1000;
	g_spuVoice[0].pitch = 0x1000;
	g_spuVoice[0].volL = g_spuVoice[0].volR = 0x1000;
	g_spuVoice[0].adsr1 = 0x000F;					/* fastest attack */
	g_spuVoice[0].adsr2 = 0x1F00;					/* sustain holds */
	Spu_KeyOn(0);
	Spu_Unlock();
	Spu_RenderFrames(out, 640);
	int voice = out[639 * 2];
	bool steady = voice > 100;
	for (int i = 576; i < 640 && steady; i++)
		steady = out[i * 2] == voice && out[i * 2 + 1] == voice;
	check(steady, "CD mixer: the test voice holds a steady level");

	for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
		mono[i] = 30000;
	Spu_CdInClear();
	Spu_CdInPush(mono, XA_SECTOR_SAMPLES);
	Spu_Lock();
	g_spuCdMixOn = 1;
	Spu_Unlock();
	Spu_RenderFrames(out, 640);
	bool rides = true;
	for (int i = 128; i < 640 && rides; i++)
	{
		int d = out[i * 2] - (31997 + voice);
		rides = d >= -1 && d <= 1 && out[i * 2] < 32765 &&
				out[i * 2 + 1] == out[i * 2];
	}
	check(rides, "CD mixer: a voice rides on top of a flattened line");
	if (!rides)
		std::printf("  (voice alone %d, with the line %d)\n", voice, out[300 * 2]);

	cdSliceDone();
}

/*****************************************************************************/
/*	Stereo CD slice (M7): distinct L/R constants at 37.8kHz through a CROSS
	ATV matrix must come out swapped, with the same vol arithmetic.  */
static void stereoMixSliceTest(void)
{
	cdSliceSetup(kAtvCross, 0x7FFF);
	Spu_CdInSetRate(37800);

	const int16_t kL = 1000, kR = -3000;
	static int16_t pairs[4096 * 2];
	for (int i = 0; i < 4096; i++)
	{
		pairs[i * 2] = kL;
		pairs[i * 2 + 1] = kR;
	}
	Spu_CdInPushStereo(pairs, 4096);

	static int16_t outBuf[520 * 2];
	Spu_RenderFrames(outBuf, 520);

	/*	the resampler unit in step with the mixer's: six frames in, seven
		out, each through the crossed matrix  */
	XaResampler ref;
	XaResample_Reset(&ref);
	int16_t group[XA_RESAMPLE_PHASES * 2];
	int held = 0, at = 0, bad = -1;
	for (int n = 0; n < 520 && bad < 0; n++)
	{
		if (at >= held)
		{
			held = 0;
			while (!held)
				held = XaResample_Push37800(&ref, kL, kR, group);
			at = 0;
		}
		int l = group[at * 2], r = group[at * 2 + 1];
		at++;
		if (outBuf[n * 2 + 0] != cdExpect(l, r, kAtvCross, 0x7FFF, 0) ||
			outBuf[n * 2 + 1] != cdExpect(l, r, kAtvCross, 0x7FFF, 1))
			bad = n;
	}
	check(bad < 0, "stereo CD slice: 37.8kHz pairs through a cross ATV matrix");
	if (bad >= 0)
		std::printf("  (first differing frame %d: %d,%d)\n", bad,
					outBuf[bad * 2], outBuf[bad * 2 + 1]);
	/*	settled: left carries the right input and the reverse, 0.85 dB down
		and a dozen steps lower still - this path drops each product's low
		bits before it sums (-3000 -> -2734..-2726, 1000 -> 887..893)  */
	bool swapped = true;
	for (int i = 128; i < 520 && swapped; i++)
		swapped = outBuf[i * 2] >= -2734 && outBuf[i * 2] <= -2726 &&
				  outBuf[i * 2 + 1] >= 887 && outBuf[i * 2 + 1] <= 893;
	check(swapped, "stereo CD slice: channels cross, 0.85 dB under their level");

	/*	rate accounting: 520 output frames at 37800/44100 are ~445 ring
		frames, drawn six at a time - at most one group ahead.  */
	unsigned used = 4096 - Spu_CdInCount();
	unsigned expectUsed = (unsigned)(((int64_t)520 * 37800) / 44100);
	check(used >= expectUsed && used <= expectUsed + 6 && used % 6 == 0,
		  "stereo CD slice: ring drains at the source rate, a group at a time");

	cdSliceDone();
}

/*****************************************************************************/
/*	The resampler unit on its own (cd/xa_resample.cpp, issue #115).  */
static void resamplerTests(void)
{
	/*	the level: every phase passes 0.9054..0.9071 of a steady input  */
	bool sumsOk = true;
	for (int t = 0; t < XA_RESAMPLE_PHASES; t++)
	{
		int a = 0, b = 0;
		for (int i = 0; i < 29; i++)
			a += g_xaTaps37800[t][i];
		for (int i = 0; i < 25; i++)
			b += g_xaTaps18900[t][i];
		sumsOk = sumsOk && a >= 29669 && a <= 29725 && b >= 29669 && b <= 29725;
	}
	check(sumsOk, "resampler: every phase's taps sum to 29669..29725 of 32768 (-0.85 dB)");

	/*	-------- 18.9kHz, one impulse (source frame 0: 0x4000 left, -0x4000
		right).  Output n has phase (6 + 3n) % 7 and has taken m = (6 + 3n)
		/ 7 frames; its 25 taps cover frames m-26 .. m-2, oldest first - so
		frame 0 meets tap 26 - m.  3 frames in for every 7 out.  */
	{
		XaResampler rs;
		XaResample_Reset(&rs);
		bool ok = true;
		int pulls = 0;
		for (int n = 0; n < 7 * 12 && ok; n++)
		{
			int phase = (6 + 3 * n) % 7, m = (6 + 3 * n) / 7;
			if (XaResample_Need18900(&rs))
			{
				XaResample_Push18900(&rs, (int16_t)(pulls ? 0 : 0x4000),
									 (int16_t)(pulls ? 0 : -0x4000));
				pulls++;
			}
			int16_t l, r;
			XaResample_Out18900(&rs, &l, &r);
			int tap = (m >= 2 && m <= 26) ? g_xaTaps18900[phase][26 - m] : 0;
			ok = pulls == m && l == ((0x4000 * tap) >> 15) &&
				 r == ((-0x4000 * tap) >> 15);
			if (!ok)
				std::printf("  18.9kHz output %d (phase %d, %d frames in): %d,%d\n",
							n, phase, pulls, l, r);
		}
		check(ok, "resampler 18.9kHz: an impulse reads out every tap in place");
		check(pulls == 36, "resampler 18.9kHz: 3 source frames per 7 outputs");
	}

	/*	-------- 37.8kHz, one impulse at source frame k, for k = 0..5 so
		every tap is read.  The group that follows c frames has tap i on the
		frame i back from the write position: frame k meets tap c - k (1 ..
		28), and tap 0 meets the slot about to be overwritten, the frame 32
		back (c - k == 32: k = 4, c = 36).  7 out for every 6 in.  */
	{
		bool ok = true;
		int outputs = 0;
		for (int k = 0; k < 6 && ok; k++)
		{
			XaResampler rs;
			XaResample_Reset(&rs);
			for (int c = 1; c <= 48 && ok; c++)
			{
				int16_t out[XA_RESAMPLE_PHASES * 2];
				bool hit = (c - 1 == k);
				int got = XaResample_Push37800(&rs, (int16_t)(hit ? 0x4000 : 0),
											   (int16_t)(hit ? -0x4000 : 0), out);
				ok = got == (c % 6 == 0 ? XA_RESAMPLE_PHASES : 0);
				outputs += got;
				if (!got)
					continue;
				int i = c - k;
				if (i == 32)
					i = 0;
				else if (i < 1 || i > 28)
					i = -1;
				for (int j = 0; j < XA_RESAMPLE_PHASES && ok; j++)
				{
					int tap = i < 0 ? 0 : g_xaTaps37800[j][i];
					ok = out[j * 2] == ((0x4000 * tap) >> 15) &&
						 out[j * 2 + 1] == ((-0x4000 * tap) >> 15);
					if (!ok)
						std::printf("  37.8kHz impulse at %d, after %d frames, output %d: %d,%d\n",
									k, c, j, out[j * 2], out[j * 2 + 1]);
				}
			}
		}
		check(ok, "resampler 37.8kHz: an impulse reads out every tap in place");
		check(outputs == 6 * 8 * 7, "resampler 37.8kHz: 7 outputs per 6 source frames");
	}

	/*	-------- both clamp.  Full-scale frames with each tap's own sign add
		up to 32767 * (the taps' magnitudes, over 41,000) >> 15 - past 16
		bits either way, and the output must be the rail, not a wrap.  */
	{
		/*	18.9kHz: output 64 has phase 2 and 28 frames in, so its taps
			cover frames 2..26  */
		XaResampler rs;
		XaResample_Reset(&rs);
		int pulls = 0;
		int16_t l = 0, r = 0;
		for (int n = 0; n <= 64; n++)
		{
			if (XaResample_Need18900(&rs))
			{
				int tap = (pulls >= 2 && pulls <= 26) ? g_xaTaps18900[2][pulls - 2] : 0;
				int16_t s = (int16_t)(tap > 0 ? 32767 : tap < 0 ? -32767 : 0);
				XaResample_Push18900(&rs, s, (int16_t)-s);
				pulls++;
			}
			XaResample_Out18900(&rs, &l, &r);
		}
		check(l == 32767 && r == -32768, "resampler 18.9kHz: the sum clamps to 16 bits");

		/*	37.8kHz: the group after 30 frames, Table3 (output 2): tap i is
			frame 30 - i  */
		XaResample_Reset(&rs);
		int16_t out[XA_RESAMPLE_PHASES * 2] = { 0 };
		int got = 0;
		for (int f = 0; f < 30; f++)
		{
			int i = 30 - f;
			int tap = (i >= 1 && i <= 28) ? g_xaTaps37800[2][i] : 0;
			int16_t s = (int16_t)(tap > 0 ? 32767 : tap < 0 ? -32767 : 0);
			got = XaResample_Push37800(&rs, s, (int16_t)-s, out);
		}
		check(got == XA_RESAMPLE_PHASES && out[2 * 2] == 32767 && out[2 * 2 + 1] == -32768,
			  "resampler 37.8kHz: the sum clamps to 16 bits");
	}

	/*	-------- real data: the two decoded fixtures (ffmpeg's decode, which
		the decoder is held to above) against the Python implementation  */
	FILE *fm = fopen("port/tests/xa_fixture_golden.pcm", "rb");
	FILE *fmg = fopen("port/tests/xa_resample_golden.pcm", "rb");
	FILE *fs = fopen("port/tests/xa_stereo_golden.pcm", "rb");
	FILE *fsg = fopen("port/tests/xa_stereo_resample_golden.pcm", "rb");
	if (!fm || !fmg || !fs || !fsg)
	{
		std::printf("xa_test: resample fixtures not found (run from the repo "
					"root) - resampled goldens SKIPPED\n");
		g_skipped++;
	}
	else
	{
		enum { kMono = 4 * 4032, kMonoOut = kMono * 7 / 3 + 1,
			   kPairs = 2 * 2016, kPairsOut = kPairs * 7 / 6 };
		static int16_t src[kMono], gold[kMonoOut + 1];
		check(fread(src, 2, kMono, fm) == kMono, "decoded mono fixture is 4 sectors");
		check(fread(gold, 2, kMonoOut + 1, fmg) == kMonoOut,
			  "resampled mono golden is 37633 samples");

		XaResampler rs;
		XaResample_Reset(&rs);
		int at = 0, n = 0, wrong = 0;
		for (;;)
		{
			if (XaResample_Need18900(&rs))
			{
				if (at == kMono)
					break;
				XaResample_Push18900(&rs, src[at], src[at]);
				at++;
			}
			int16_t l, r;
			XaResample_Out18900(&rs, &l, &r);
			if (n < kMonoOut && (l != gold[n] || r != gold[n]))
				wrong++;
			n++;
		}
		if (wrong || n != kMonoOut)
			std::printf("  18.9kHz real data: %d outputs, %d differ\n", n, wrong);
		check(n == kMonoOut && wrong == 0,
			  "real Track1.Ixa speech resamples bit-identical to the Python model");

		static int16_t spairs[kPairs * 2], sgold[kPairsOut * 2 + 2];
		check(fread(spairs, 2, kPairs * 2, fs) == kPairs * 2,
			  "decoded stereo fixture is 2 sectors");
		check(fread(sgold, 2, kPairsOut * 2 + 2, fsg) == kPairsOut * 2,
			  "resampled stereo golden is 4704 pairs");
		XaResample_Reset(&rs);
		n = wrong = 0;
		for (int i = 0; i < kPairs; i++)
		{
			int16_t out[XA_RESAMPLE_PHASES * 2];
			int got = XaResample_Push37800(&rs, spairs[i * 2], spairs[i * 2 + 1], out);
			for (int j = 0; j < got * 2; j++, n++)
				if (n < kPairsOut * 2 && out[j] != sgold[n])
					wrong++;
		}
		if (wrong || n != kPairsOut * 2)
			std::printf("  37.8kHz real data: %d outputs, %d differ\n", n / 2, wrong);
		check(n == kPairsOut * 2 && wrong == 0,
			  "real thq.str movie sound resamples bit-identical to the Python model");
	}
	if (fm) fclose(fm);
	if (fmg) fclose(fmg);
	if (fs) fclose(fs);
	if (fsg) fclose(fsg);
}

int main(void)
{
	static uint8_t	user[XA_SECTOR_USER_BYTES];
	static int16_t	out[XA_SECTOR_SAMPLES];
	int32_t			h1, h2;

	/*	-------- 1a: silence in, silence out  */
	memset(user, 0, sizeof(user));
	h1 = h2 = 0;
	XaAdpcm_DecodeSector4bitMono(user, out, &h1, &h2);
	bool allZero = true;
	for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
		allZero = allZero && out[i] == 0;
	check(allZero && h1 == 0 && h2 == 0, "zero sector decodes to silence");

	/*	-------- 1b: filter 0 = pure (nibble<<12 sign-extended) >> shift  */
	{
		uint8_t params[8]     = { 0, 1, 4, 12, 0, 2, 3, 5 };	/* filter 0, varied shifts */
		uint8_t nib[8][28];
		for (int b = 0; b < 8; b++)
			for (int i = 0; i < 28; i++)
				nib[b][i] = (uint8_t)((b * 5 + i) & 0x0F);
		memset(user, 0, sizeof(user));
		buildGroup(user, params, nib);

		h1 = h2 = 0;
		XaAdpcm_DecodeSector4bitMono(user, out, &h1, &h2);
		bool ok = true;
		for (int b = 0; b < 8 && ok; b++)
			for (int i = 0; i < 28; i++)
			{
				int expect = (int16_t)(nib[b][i] << 12) >> params[b];
				if (out[b * 28 + i] != expect)
				{
					std::printf("  block %d sample %d: got %d expect %d\n",
								b, i, out[b * 28 + i], expect);
					ok = false;
					break;
				}
			}
		check(ok, "filter-0 blocks are nibble>>shift exactly");
	}

	/*	-------- 2: cross-oracle vs the SPU ADPCM decoder.
		Feed the identical nibble stream + params through both layouts with
		threaded history; every sample must match.  Covers filters 1-3,
		block-to-block and group-to-group history continuity.  */
	{
		uint8_t params[8];
		uint8_t nib[8][28];
		unsigned seed = 0x2D5;
		for (int b = 0; b < 8; b++)
		{
			int filter = 1 + (b % 3);			/* 1,2,3 */
			int shift  = 2 + (b % 5);
			params[b] = (uint8_t)((filter << 4) | shift);
			for (int i = 0; i < 28; i++)
			{
				seed = seed * 1103515245 + 12345;
				nib[b][i] = (uint8_t)((seed >> 16) & 0x0F);
			}
		}
		/*	the same group in all 18 slots - the SPU chain below then runs
			18x8 blocks, so cross-group history continuity is covered too  */
		for (int grp = 0; grp < 18; grp++)
			buildGroup(user + grp * 128, params, nib);

		h1 = h2 = 0;
		XaAdpcm_DecodeSector4bitMono(user, out, &h1, &h2);

		int16_t spuOut[28];
		int16_t sh1 = 0, sh2 = 0;
		bool ok = true;
		for (int blk = 0; blk < 18 * 8 && ok; blk++)
		{
			int b = blk % 8;
			uint8_t block[16];
			block[0] = params[b];				/* same (filter<<4)|shift byte */
			block[1] = 0;
			memset(block + 2, 0, 14);
			for (int i = 0; i < 28; i++)
				block[2 + (i >> 1)] |= (uint8_t)(nib[b][i] << ((i & 1) * 4));
			SpuAdpcm_DecodeBlock(block, spuOut, &sh1, &sh2);
			for (int i = 0; i < 28; i++)
				if (out[blk * 28 + i] != spuOut[i])
				{
					std::printf("  block %d sample %d: xa %d spu %d\n",
								blk, i, out[blk * 28 + i], spuOut[i]);
					ok = false;
					break;
				}
		}
		check(ok, "XA layout matches the SPU decoder on the same nibble stream");
		check(h1 == sh1 && h2 == sh2, "history matches the SPU decoder");
	}

	/*	-------- 3: real Track1.Ixa sectors vs the ffmpeg golden  */
	FILE *fs = fopen("port/tests/xa_fixture_sectors.bin", "rb");
	FILE *fg = fopen("port/tests/xa_fixture_golden.pcm", "rb");
	if (!fs || !fg)
	{
		std::printf("xa_test: fixtures not found (run from the repo root) - "
					"real-data golden SKIPPED\n");
		g_skipped++;
		if (fs) fclose(fs);
		if (fg) fclose(fg);
	}
	else
	{
		static uint8_t	sector[2336];
		static int16_t	golden[4 * XA_SECTOR_SAMPLES];
		size_t gn = fread(golden, 2, 4 * XA_SECTOR_SAMPLES, fg);
		fclose(fg);
		check(gn == 4 * XA_SECTOR_SAMPLES, "golden pcm is 4 sectors long");

		h1 = h2 = 0;
		int mismatches = 0, maxDiff = 0, firstBad = -1;
		for (int s = 0; s < 4; s++)
		{
			check(fread(sector, 1, 2336, fs) == 2336, "fixture sector read");
			check(sector[2] & 0x04, "fixture sector is XA audio");
			check(sector[3] == 0x04, "fixture coding is mono 18.9kHz 4-bit");
			/*	raw sector = [8-byte subheader][2328 data]; user area first  */
			XaAdpcm_DecodeSector4bitMono(sector + 8, out, &h1, &h2);
			for (int i = 0; i < XA_SECTOR_SAMPLES; i++)
			{
				int d = out[i] - golden[s * XA_SECTOR_SAMPLES + i];
				if (d)
				{
					if (firstBad < 0)
						firstBad = s * XA_SECTOR_SAMPLES + i;
					mismatches++;
					if (d < 0) d = -d;
					if (d > maxDiff) maxDiff = d;
				}
			}
		}
		fclose(fs);
		if (mismatches)
			std::printf("  real-data: %d/%d samples differ from ffmpeg, "
						"max |diff| %d, first at %d\n",
						mismatches, 4 * XA_SECTOR_SAMPLES, maxDiff, firstBad);
		check(mismatches == 0, "real Track1.Ixa sectors decode bit-identical to ffmpeg");
	}

	/*	-------- 3b: stereo decode (M7 STR audio)  */
	{
		static uint8_t	suser[XA_SECTOR_USER_BYTES];
		static int16_t	pairs[2 * XA_SECTOR_PAIRS];
		uint8_t params[8];
		uint8_t nib[8][28];

		/*	filter 0, varied shifts, distinct nibbles per unit: assert the
			L/R interleave places even units at [2i], odd at [2i+1], in
			unit-pair time order.  */
		for (int b = 0; b < 8; b++)
		{
			params[b] = (uint8_t)(b % 5);		/* filter 0, shift 0..4 */
			for (int i = 0; i < 28; i++)
				nib[b][i] = (uint8_t)((b * 3 + i) & 0x0F);
		}
		memset(suser, 0, sizeof(suser));
		buildGroup(suser, params, nib);
		int32_t l1 = 0, l2 = 0, r1 = 0, r2 = 0;
		XaAdpcm_DecodeSector4bitStereo(suser, pairs, &l1, &l2, &r1, &r2);
		bool ok = true;
		for (int u = 0; u < 8 && ok; u++)
			for (int i = 0; i < 28; i++)
			{
				int expect = (int16_t)(nib[u][i] << 12) >> params[u];
				int at = ((u / 2) * 28 + i) * 2 + (u & 1);
				if (pairs[at] != expect)
				{
					std::printf("  stereo unit %d sample %d: got %d expect %d\n",
								u, i, pairs[at], expect);
					ok = false;
					break;
				}
			}
		check(ok, "stereo: filter-0 units land interleaved L/R in pair order");

		/*	channel independence: identical nibbles+params on L and R with a
			history-using filter must produce identical channels.  */
		for (int b = 0; b < 8; b++)
		{
			params[b] = (uint8_t)((2 << 4) | 3);	/* filter 2, shift 3 */
			for (int i = 0; i < 28; i++)
				nib[b][i] = (uint8_t)((7 * (b / 2) + i * 5) & 0x0F);
		}
		for (int b = 0; b < 8; b += 2)
			memcpy(nib[b + 1], nib[b], 28);		/* R mirrors L */
		for (int grp = 0; grp < 18; grp++)
			buildGroup(suser + grp * 128, params, nib);
		l1 = l2 = r1 = r2 = 0;
		XaAdpcm_DecodeSector4bitStereo(suser, pairs, &l1, &l2, &r1, &r2);
		ok = true;
		for (int i = 0; i < XA_SECTOR_PAIRS && ok; i++)
			ok = pairs[i * 2] == pairs[i * 2 + 1];
		check(ok && l1 == r1 && l2 == r2,
			  "stereo: mirrored input decodes to identical channels");
	}

	/*	-------- 3c: real thq.str stereo sectors vs the ffmpeg golden  */
	{
		FILE *ss = fopen("port/tests/xa_stereo_sectors.bin", "rb");
		FILE *sg = fopen("port/tests/xa_stereo_golden.pcm", "rb");
		if (!ss || !sg)
		{
			std::printf("xa_test: stereo fixtures not found (run from the repo "
						"root) - stereo golden SKIPPED\n");
			g_skipped++;
			if (ss) fclose(ss);
			if (sg) fclose(sg);
		}
		else
		{
			static uint8_t	sector[2336];
			static int16_t	pairs[XA_SECTOR_PAIRS * 2];
			static int16_t	golden[2 * XA_SECTOR_PAIRS * 2];
			size_t gn = fread(golden, 2, 2 * XA_SECTOR_PAIRS * 2, sg);
			fclose(sg);
			check(gn == 2 * XA_SECTOR_PAIRS * 2, "stereo golden is 2 sectors");

			int32_t l1 = 0, l2 = 0, r1 = 0, r2 = 0;
			int mismatches = 0;
			for (int s = 0; s < 2; s++)
			{
				check(fread(sector, 1, 2336, ss) == 2336, "stereo sector read");
				check(sector[3] == 0x01, "fixture coding is stereo 37.8kHz 4-bit");
				XaAdpcm_DecodeSector4bitStereo(sector + 8, pairs,
											   &l1, &l2, &r1, &r2);
				for (int i = 0; i < XA_SECTOR_PAIRS * 2; i++)
					if (pairs[i] != golden[s * XA_SECTOR_PAIRS * 2 + i])
						mismatches++;
			}
			fclose(ss);
			if (mismatches)
				std::printf("  stereo real-data: %d samples differ\n", mismatches);
			check(mismatches == 0,
				  "real thq.str stereo sectors decode bit-identical to ffmpeg");
		}
	}

	resamplerTests();
	streamEngineTests();
	noGapTest();
	mixSliceTest();
	cdSwingTest();
	cdSaturationTest();
	stereoMixSliceTest();

	if (g_failures)
	{
		std::printf("xa_test: %d failure(s)\n", g_failures);
		return 1;
	}
	if (g_skipped)
		return testSkipExit("xa_test", g_skipped);	/* 77, or 1 under SBSP_TEST_STRICT */
	std::printf("xa_test: all passed\n");
	return 0;
}
