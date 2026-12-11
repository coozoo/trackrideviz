#pragma once

#include "telemetrysession.h"
#include "../video/cutlist.h"

// Where a ride begins and ends is often where its rider lives. The gauges get the
// data without the positions of the first and last meters of the route: maps draw
// the route between, coordinates show none there. Every other channel (speed,
// distance, heart rate) keeps its real values. The video of those stretches, where the camera
// may show the house, is left out of the export too: placed by the sync, so it follows it.
struct HiddenEnds
{
    static constexpr double DefaultMeters = 400.0;

    bool on{true};
    double meters{DefaultMeters};   // from the first and the last point, as the crow flies
    bool cutVideo{true};            // the video of those stretches cut as well

    bool hides() const { return on && meters > 0.0; }
    bool operator==(const HiddenEnds &other) const
    {
        return on == other.on && meters == other.meters && cutVideo == other.cutVideo;
    }
    bool operator!=(const HiddenEnds &other) const { return !(*this == other); }

    // The data times the route's ends were ridden: `start` from the first position to
    // where the route is `meters` long, `end` from as far before the last one to it. Both
    // empty (start == end) when nothing is hidden; a route shorter than both ends is
    // hidden whole, in `start`.
    struct Stretches
    {
        double startFrom{0.0};
        double startTo{0.0};
        double endFrom{0.0};
        double endTo{0.0};
    };
    Stretches stretches(const TelemetrySession &session) const;

    // `session` without the positions of those stretches; the same pointer when nothing is hidden.
    TelemetrySessionPtr apply(const TelemetrySessionPtr &session) const;

    // The stretches as cuts of a video `videoDuration` s long placed by `sync`; none unless the
    // video is cut too.
    QVector<TimeRange> videoCuts(const Stretches &hidden, const SyncMap &sync, double videoDuration) const;
    // `cuts` with those added
    QVector<TimeRange> withVideoCuts(const QVector<TimeRange> &cuts, const Stretches &hidden, const SyncMap &sync,
                                     double videoDuration) const;
};
