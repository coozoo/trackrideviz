#include "hiddenends.h"

#include "channelids.h"
#include "geo.h"

#include <algorithm>
#include <cmath>
#include <memory>

namespace
{
// a moment just before or after a sample, so the sample itself stays
constexpr double kApart = 1e-6;
}

HiddenEnds::Stretches HiddenEnds::stretches(const TelemetrySession &session) const
{
    Stretches result;
    const Channel *lat = session.channel(ChannelId::PositionLat);
    const Channel *lon = session.channel(ChannelId::PositionLon);
    if (!hides() || !lat || !lon || lat->isEmpty())
        {
            return result;
        }
    QVector<double> times;
    QVector<double> lats;
    QVector<double> lons;
    times.reserve(lat->count());
    for (int i = 0; i < lat->count(); ++i)
        {
            bool ok = false;
            const double la = lat->valueAtIndex(i);
            const double lo = lon->valueAt(lat->timeAt(i), &ok);
            if (ok && std::isfinite(la) && std::isfinite(lo))
                {
                    times.append(lat->timeAt(i));
                    lats.append(la);
                    lons.append(lo);
                }
        }
    if (times.isEmpty())
        {
            return result;
        }
    // As the crow flies from the first and the last point: a rider standing at the door, the GPS
    // wandering, goes nowhere; winding streets do not lead out of the circle sooner. The route
    // shows from the first moment out of the circle around the start to the last one out of
    // the circle around the end; coming by again in between is shown.
    const int n = times.size();
    int first = -1;
    for (int i = 0; i < n && first < 0; ++i)
        {
            if (Geo::distanceMeters(lats.first(), lons.first(), lats.at(i), lons.at(i)) >= meters)
                {
                    first = i;
                }
        }
    int last = -1;
    for (int i = n - 1; i >= 0 && last < 0; --i)
        {
            if (Geo::distanceMeters(lats.last(), lons.last(), lats.at(i), lons.at(i)) >= meters)
                {
                    last = i;
                }
        }
    result.startFrom = times.first();
    result.endTo = times.last();
    if (first < 0 || last < 0 || last < first)
        {
            // never far enough from where it began or ended: all of it is hidden
            result.startTo = result.endTo;
            result.endFrom = result.endTo;
            return result;
        }
    result.startTo = times.at(first);
    result.endFrom = times.at(last);
    return result;
}

QVector<TimeRange> HiddenEnds::videoCuts(const Stretches &hidden, const SyncMap &sync, double videoDuration) const
{
    QVector<TimeRange> result;
    if (!hides() || !cutVideo || videoDuration <= 0.0)
        {
            return result;
        }
    for (const TimeRange &data : {TimeRange{hidden.startFrom, hidden.startTo}, TimeRange{hidden.endFrom, hidden.endTo}})
        {
            if (data.length() <= 0.0)
                {
                    continue;
                }
            // the moments of the data where the video shows them, within it
            const TimeRange range{std::clamp(sync.videoTime(data.start), 0.0, videoDuration),
                                  std::clamp(sync.videoTime(data.end), 0.0, videoDuration)};
            if (range.length() > 0.0)
                {
                    result.append(range);
                }
        }
    return result;
}

QVector<TimeRange> HiddenEnds::withVideoCuts(const QVector<TimeRange> &cuts, const Stretches &hidden, const SyncMap &sync,
                                             double videoDuration) const
{
    const QVector<TimeRange> more = videoCuts(hidden, sync, videoDuration);
    return more.isEmpty() ? cuts : CutList::normalized(cuts + more, videoDuration);
}

TelemetrySessionPtr HiddenEnds::apply(const TelemetrySessionPtr &session) const
{
    if (!session || !hides())
        {
            return session;
        }
    const Stretches hidden = stretches(*session);
    if (hidden.startTo <= hidden.startFrom && hidden.endTo <= hidden.endFrom)
        {
            return session;
        }
    // the channels' samples are shared with the original until one is changed
    auto copy = std::make_shared<TelemetrySession>(*session);
    for (const char *id : {ChannelId::PositionLat, ChannelId::PositionLon})
        {
            if (!copy->hasChannel(id))
                {
                    continue;
                }
            Channel &channel = copy->channelForWriting(id, QString());
            if (hidden.startTo >= hidden.endTo)
                {
                    channel.removeBetween(hidden.startFrom - kApart, hidden.endTo + kApart);
                    continue;
                }
            if (hidden.startTo > hidden.startFrom)
                {
                    channel.removeBetween(hidden.startFrom - kApart, hidden.startTo - kApart);
                }
            if (hidden.endTo > hidden.endFrom)
                {
                    channel.removeBetween(hidden.endFrom + kApart, hidden.endTo + kApart);
                }
        }
    return copy;
}
