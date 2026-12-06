#pragma once

#include "../telemetry/telemetrysession.h"

#include <QCoreApplication>
#include <QDateTime>

// Finds where a video sits on the telemetry timeline.
//
// The result is one number, the sync offset:
//     telemetry time = video time + offset
// i.e. the telemetry time (seconds from session start) of the first video frame.
class VideoSync
{
    Q_DECLARE_TR_FUNCTIONS(VideoSync)

public:
    struct Result
    {
        bool ok{false};
        double offsetSeconds{0.0};
        // User-facing: what the offset is based on, or why there is none.
        QString explanation;
        // by a GoPro's satellite clock: exact, not a guess
        bool cameraClock{false};
    };

    // By the clocks: a GoPro's satellite clock in the video where it has one (exact to a fraction
    // of a second, whatever the time zones), else the time in the file name (match(), the
    // computer's time zone as the fallback). videoDuration in seconds of the video; rate: seconds
    // of the data in one of them (a time-lapse).
    static Result byClocks(const TelemetrySession &session, const QString &videoPath, double videoDuration, double rate);

    // The satellite clock's match: the camera gave `utc` at `videoTime` seconds of the video. Never
    // shifted to make the video fit the data: a video outside it was not recorded with it.
    static Result matchCameraClock(const TelemetrySession &session, const QDateTime &utc, double videoTime,
                                   double videoDuration, double rate);

    // Recording start as the camera wrote it into the file name:
    // "20250715_074932A.mp4", "VID_20250715_074932.mp4", "2025-07-15 07-49-32.mkv".
    // That is the camera's wall clock with no time zone; it is returned as if
    // it were UTC. Invalid when the name holds no date and time.
    static QDateTime wallClockFromFileName(const QString &fileName);

    // Clock match. The data's own UTC offset turns the wall clock into UTC;
    // fallbackUtcOffsetSeconds (normally this computer's time zone) is used
    // when the data does not state one. If that leaves the video outside the
    // recording, the nearest shift by whole hours (failing that, half and
    // quarter hours) that makes them overlap is taken instead: cameras set to
    // another time zone and exports that label local time as UTC are both
    // common. Such a guess can be an hour off, so the explanation says so.
    // videoDuration may be 0 when not known yet.
    static Result match(const TelemetrySession &session, const QDateTime &videoWallClock,
                        double videoDuration, int fallbackUtcOffsetSeconds);
};
