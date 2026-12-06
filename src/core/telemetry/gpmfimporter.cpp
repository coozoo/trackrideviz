#include "gpmfimporter.h"

#include "channelids.h"
#include "../video/videojoin.h"

#include <QCoreApplication>
#include <QFile>
#include <QFileInfo>
#include <QTimeZone>
#include <QtEndian>

#include <algorithm>
#include <array>
#include <cmath>

namespace
{
quint32 fourcc(const char *name)
{
    return qFromBigEndian<quint32>(name);
}

quint32 u32(const QByteArray &data, qint64 at)
{
    return at + 4 <= data.size() ? qFromBigEndian<quint32>(data.constData() + at) : 0;
}

quint64 u64(const QByteArray &data, qint64 at)
{
    return at + 8 <= data.size() ? qFromBigEndian<quint64>(data.constData() + at) : 0;
}

// --- the MP4 around the data ------------------------------------------------

struct Box
{
    quint32 type{0};
    qint64 start{0};   // of its contents
    qint64 size{0};    // of its contents
};

// The boxes directly inside a stretch of `data`.
QVector<Box> boxesIn(const QByteArray &data, qint64 from, qint64 length)
{
    QVector<Box> boxes;
    qint64 at = from;
    const qint64 end = std::min<qint64>(from + length, data.size());
    while (at + 8 <= end)
        {
            qint64 size = u32(data, at);
            qint64 header = 8;
            if (size == 1)
                {
                    size = qint64(u64(data, at + 8));
                    header = 16;
                }
            else if (size == 0)
                {
                    size = end - at;
                }
            if (size < header || at + size > end)
                {
                    break;
                }
            boxes.append({u32(data, at + 4), at + header, size - header});
            at += size;
        }
    return boxes;
}

bool find(const QByteArray &data, const Box &parent, const char *type, Box *found)
{
    for (const Box &box : boxesIn(data, parent.start, parent.size))
        {
            if (box.type == fourcc(type))
                {
                    *found = box;
                    return true;
                }
        }
    return false;
}

// Where each sample of a track is in the file, how long it is there and on the clock.
struct Sample
{
    qint64 offset{0};
    qint64 size{0};
    double start{0.0};
    double duration{0.0};
};

// The samples of the "gpmd" track of a `moov` box; empty when it has none.
QVector<Sample> dataSamples(const QByteArray &moov)
{
    for (const Box &track : boxesIn(moov, 0, moov.size()))
        {
            Box mdia, mdhd, minf, stbl, stsd, stts, stsc, stsz, chunks;
            if (track.type != fourcc("trak") || !find(moov, track, "mdia", &mdia) || !find(moov, mdia, "mdhd", &mdhd)
                    || !find(moov, mdia, "minf", &minf) || !find(moov, minf, "stbl", &stbl)
                    || !find(moov, stbl, "stsd", &stsd) || !find(moov, stbl, "stts", &stts)
                    || !find(moov, stbl, "stsc", &stsc) || !find(moov, stbl, "stsz", &stsz))
                {
                    continue;
                }
            // the kind of the track's samples: after version/flags, the count, and the entry's size
            if (u32(moov, stsd.start + 12) != fourcc("gpmd"))
                {
                    continue;
                }
            const bool wide = find(moov, stbl, "co64", &chunks);
            if (!wide && !find(moov, stbl, "stco", &chunks))
                {
                    continue;
                }
            const bool longTimes = quint8(moov.at(mdhd.start)) == 1;
            const double timescale = std::max<quint32>(1, u32(moov, mdhd.start + (longTimes ? 20 : 12)));

            // sizes
            // Counts the file states are held to what its tables have room for: a damaged or made-up
            // file could otherwise ask for billions of turns of the loops below. The camera writes a
            // sample a second: a million is eleven days of video.
            constexpr quint32 kMaxSamples = 1000000;
            const auto entries = [](const Box &table, qint64 header, qint64 entrySize)
            {
                return quint32(std::clamp<qint64>((table.size - header) / entrySize, 0, kMaxSamples));
            };
            const quint32 sameSize = u32(moov, stsz.start + 4);
            const quint32 count = sameSize ? std::min<quint32>(u32(moov, stsz.start + 8), kMaxSamples)
                                  : std::min(u32(moov, stsz.start + 8), entries(stsz, 12, 4));
            QVector<Sample> samples;
            samples.resize(count);
            for (quint32 i = 0; i < count; ++i)
                {
                    samples[i].size = sameSize ? sameSize : u32(moov, stsz.start + 12 + 4 * qint64(i));
                }
            // times: runs of samples of one length
            const quint32 runs = std::min(u32(moov, stts.start + 4), entries(stts, 8, 8));
            double clock = 0.0;
            quint32 index = 0;
            for (quint32 r = 0; r < runs && index < count; ++r)
                {
                    const quint32 length = u32(moov, stts.start + 8 + 8 * qint64(r));
                    const double each = u32(moov, stts.start + 12 + 8 * qint64(r)) / timescale;
                    for (quint32 k = 0; k < length && index < count; ++k, ++index)
                        {
                            samples[index].start = clock;
                            samples[index].duration = each;
                            clock += each;
                        }
                }
            // places: chunks of the file, each holding some samples one after another
            const quint32 chunkCount = std::min(u32(moov, chunks.start + 4), entries(chunks, 8, wide ? 8 : 4));
            const quint32 groups = std::min(u32(moov, stsc.start + 4), entries(stsc, 8, 12));
            index = 0;
            for (quint32 g = 0; g < groups && index < count; ++g)
                {
                    const quint32 first = u32(moov, stsc.start + 8 + 12 * qint64(g));
                    const quint32 perChunk = u32(moov, stsc.start + 12 + 12 * qint64(g));
                    const quint32 next = g + 1 < groups ? u32(moov, stsc.start + 8 + 12 * qint64(g + 1)) : chunkCount + 1;
                    for (quint32 chunk = first; chunk < next && chunk <= chunkCount && index < count; ++chunk)
                        {
                            qint64 at = wide ? qint64(u64(moov, chunks.start + 8 + 8 * qint64(chunk - 1)))
                                        : qint64(u32(moov, chunks.start + 8 + 4 * qint64(chunk - 1)));
                            for (quint32 k = 0; k < perChunk && index < count; ++k, ++index)
                                {
                                    samples[index].offset = at;
                                    at += samples[index].size;
                                }
                        }
                }
            samples.resize(index);
            return samples;
        }
    return {};
}

// --- the data itself --------------------------------------------------------

struct Fix
{
    double time{0.0};   // s on the video's clock
    double lat{0.0};
    double lon{0.0};
    double ele{0.0};
    double speed{0.0};  // over the ground, m/s
};

// One reading of a three-axis sensor, in the camera's own axes.
struct Motion
{
    double time{0.0};
    double x{0.0};
    double y{0.0};
    double z{0.0};
};

struct Reading
{
    QVector<Fix> fixes;
    QVector<Motion> accel;      // m/s2, ACCL
    QVector<Motion> gyro;       // rad/s, GYRO
    QDateTime firstUtc;         // the clock at ...
    double firstUtcTime{0.0};   // ... this moment of the video
};

// What one stream of a payload says about itself before its samples come.
struct Stream
{
    QVector<double> scale;
    int fix{-1};          // GPSF: 0 none, 2 or 3; -1 not said
    QDateTime utc;        // GPSU
};

double scaled(qint32 raw, const QVector<double> &scale, int column)
{
    const double by = column < scale.size() ? scale.at(column) : scale.isEmpty() ? 1.0 : scale.last();
    return by != 0.0 ? raw / by : raw;
}

// Levels of records within each other: a device, its streams, their records. A file nesting
// deeper is no camera's, and calling down without end would run out of stack.
constexpr int kMaxDepth = 8;

// One level of records between `at` and `end`; nested levels are read by calling itself.
void readRecords(const QByteArray &data, qint64 at, qint64 end, const GpmfImporter::Payload &payload, Stream stream,
                 Reading *reading, int depth = 0)
{
    if (depth > kMaxDepth)
        {
            return;
        }
    while (at + 8 <= end)
        {
            const quint32 key = u32(data, at);
            const char type = data.at(at + 4);
            const int size = quint8(data.at(at + 5));
            const int repeat = qFromBigEndian<quint16>(data.constData() + at + 6);
            const qint64 length = qint64(size) * repeat;
            const qint64 body = at + 8;
            if (key == 0 || body + length > end)
                {
                    return;
                }
            if (type == 0)
                {
                    // a device or one of its streams: what a stream says holds inside it only
                    readRecords(data, body, body + length, payload, key == fourcc("STRM") ? Stream() : stream, reading,
                                depth + 1);
                }
            else if (key == fourcc("SCAL"))
                {
                    stream.scale.clear();
                    for (int i = 0; i < repeat; ++i)
                        {
                            stream.scale.append(size == 2 ? double(qFromBigEndian<qint16>(data.constData() + body + 2 * i))
                                                : size == 4 ? double(qFromBigEndian<qint32>(data.constData() + body + 4 * i)) : 1.0);
                        }
                }
            else if (key == fourcc("GPSF") && length >= 4)
                {
                    stream.fix = int(u32(data, body));
                }
            else if (key == fourcc("GPSU") && length >= 16)
                {
                    // "yymmddhhmmss.sss"
                    const QString text = QString::fromLatin1(data.constData() + body, 16);
                    QDateTime utc = QDateTime::fromString("20" + text.left(12), "yyyyMMddHHmmss");
                    utc.setTimeZone(QTimeZone::utc());
                    stream.utc = utc.isValid() ? utc.addMSecs(qint64(text.mid(13, 3).toInt())) : QDateTime();
                }
            else if (key == fourcc("GPS5") && size == 20 && repeat > 0)
                {
                    // the fix is said once for all of them
                    if (stream.fix != 0)
                        {
                            for (int i = 0; i < repeat; ++i)
                                {
                                    const char *row = data.constData() + body + 20 * qint64(i);
                                    Fix fix;
                                    fix.time = payload.start + payload.duration * i / repeat;
                                    fix.lat = scaled(qFromBigEndian<qint32>(row), stream.scale, 0);
                                    fix.lon = scaled(qFromBigEndian<qint32>(row + 4), stream.scale, 1);
                                    fix.ele = scaled(qFromBigEndian<qint32>(row + 8), stream.scale, 2);
                                    fix.speed = scaled(qFromBigEndian<qint32>(row + 12), stream.scale, 3);
                                    reading->fixes.append(fix);
                                }
                            if (!reading->firstUtc.isValid() && stream.utc.isValid())
                                {
                                    reading->firstUtc = stream.utc;
                                    reading->firstUtcTime = payload.start;
                                }
                        }
                }
            else if ((key == fourcc("ACCL") || key == fourcc("GYRO")) && type == 's' && size == 6 && repeat > 0)
                {
                    // three axes in the order the camera model writes them: which way is which
                    // is found later, from gravity and from the way the camera moves
                    QVector<Motion> &into = key == fourcc("ACCL") ? reading->accel : reading->gyro;
                    for (int i = 0; i < repeat; ++i)
                        {
                            const char *row = data.constData() + body + 6 * qint64(i);
                            into.append({payload.start + payload.duration * i / repeat,
                                         scaled(qFromBigEndian<qint16>(row), stream.scale, 0),
                                         scaled(qFromBigEndian<qint16>(row + 2), stream.scale, 1),
                                         scaled(qFromBigEndian<qint16>(row + 4), stream.scale, 2)});
                        }
                }
            else if (key == fourcc("GPS9") && size == 32 && repeat > 0)
                {
                    for (int i = 0; i < repeat; ++i)
                        {
                            const char *row = data.constData() + body + 32 * qint64(i);
                            // each with its own fix: none, 2D or 3D
                            if (qFromBigEndian<quint16>(row + 30) == 0)
                                {
                                    continue;
                                }
                            Fix fix;
                            fix.time = payload.start + payload.duration * i / repeat;
                            fix.lat = scaled(qFromBigEndian<qint32>(row), stream.scale, 0);
                            fix.lon = scaled(qFromBigEndian<qint32>(row + 4), stream.scale, 1);
                            fix.ele = scaled(qFromBigEndian<qint32>(row + 8), stream.scale, 2);
                            fix.speed = scaled(qFromBigEndian<qint32>(row + 12), stream.scale, 3);
                            reading->fixes.append(fix);
                            if (!reading->firstUtc.isValid())
                                {
                                    // days since 2000 and seconds of the day
                                    const double days = scaled(qFromBigEndian<qint32>(row + 20), stream.scale, 5);
                                    const double seconds = scaled(qFromBigEndian<qint32>(row + 24), stream.scale, 6);
                                    reading->firstUtc = QDateTime(QDate(2000, 1, 1), QTime(0, 0), QTimeZone::utc())
                                                        .addDays(qint64(days)).addMSecs(qint64(seconds * 1000.0));
                                    reading->firstUtcTime = fix.time;
                                }
                        }
                }
            // records are padded to whole words
            at = body + ((length + 3) & ~qint64(3));
        }
}
}

namespace
{
// A sensor's readings, a few hundred a second, as the mean of each twentieth of a second:
// enough for any gauge, and the shaking of the road partly evened out.
void addMotion(TelemetrySession &session, QVector<Motion> readings, const std::array<const char *, 3> &ids,
               const QString &unit, double factor)
{
    if (readings.size() < 2)
        {
            return;
        }
    std::stable_sort(readings.begin(), readings.end(), [](const Motion &a, const Motion &b)
    {
        return a.time < b.time;
    });
    constexpr double kBin = 0.05;
    Channel &x = session.channelForWriting(ids[0], unit);
    Channel &y = session.channelForWriting(ids[1], unit);
    Channel &z = session.channelForWriting(ids[2], unit);
    int i = 0;
    while (i < readings.size())
        {
            const qint64 bin = qint64(std::floor(readings.at(i).time / kBin));
            Motion sum;
            int count = 0;
            for (; i < readings.size() && qint64(std::floor(readings.at(i).time / kBin)) == bin; ++i)
                {
                    sum.x += readings.at(i).x;
                    sum.y += readings.at(i).y;
                    sum.z += readings.at(i).z;
                    ++count;
                }
            const double time = (bin + 0.5) * kBin;
            if (x.append(time, sum.x / count * factor))
                {
                    y.append(time, sum.y / count * factor);
                    z.append(time, sum.z / count * factor);
                }
        }
}
}

TelemetrySessionPtr GpmfImporter::fromPayloads(const QVector<Payload> &payloads)
{
    Reading reading;
    for (const Payload &payload : payloads)
        {
            readRecords(payload.data, 0, payload.data.size(), payload, Stream(), &reading);
        }
    // without a satellite fix there are no positions, but the G-forces are still worth having
    if (reading.fixes.isEmpty() && reading.accel.isEmpty())
        {
            return nullptr;
        }
    auto session = std::make_shared<TelemetrySession>();
    session->setSourceInfo(QStringLiteral("GoPro"));
    if (reading.firstUtc.isValid())
        {
            // the clock when the video began
            session->setStartUtc(reading.firstUtc.addMSecs(-qint64(reading.firstUtcTime * 1000.0)));
        }
    Channel &lat = session->channelForWriting(ChannelId::PositionLat, "deg");
    Channel &lon = session->channelForWriting(ChannelId::PositionLon, "deg");
    Channel &ele = session->channelForWriting(ChannelId::Elevation, "m");
    Channel &speed = session->channelForWriting(ChannelId::Speed, "m/s");
    for (const Fix &fix : std::as_const(reading.fixes))
        {
            // a position at 0, 0 is the camera's way of having none
            if (std::fabs(fix.lat) < 1e-9 && std::fabs(fix.lon) < 1e-9)
                {
                    continue;
                }
            if (lat.append(fix.time, fix.lat))
                {
                    lon.append(fix.time, fix.lon);
                    ele.append(fix.time, fix.ele);
                    speed.append(fix.time, fix.speed);
                }
        }
    if (lat.isEmpty())
        {
            if (reading.accel.isEmpty())
                {
                    return nullptr;
                }
            session->removeEmptyChannels();
            session->addWarning(QCoreApplication::translate("GpmfImporter", "The camera had no satellite fix while this video "
                                                            "was recorded: there are no positions in it, only its G-forces."));
        }
    addMotion(*session, reading.accel, {ChannelId::AccelX, ChannelId::AccelY, ChannelId::AccelZ}, "m/s2", 1.0);
    // radians to degrees
    addMotion(*session, reading.gyro, {ChannelId::GyroX, ChannelId::GyroY, ChannelId::GyroZ}, "deg/s", 57.29577951308232);
    return session;
}

namespace
{
// The length of the video the `moov` box describes, in seconds; 0 when it does not say.
double movieLength(const QByteArray &moov)
{
    Box mvhd;
    if (!find(moov, Box{0, 0, moov.size()}, "mvhd", &mvhd) || mvhd.size < 32)
        {
            return 0.0;
        }
    const bool wide = quint8(moov.at(mvhd.start)) == 1;
    if (wide && mvhd.size < 32 + 12)
        {
            return 0.0;
        }
    const double timescale = u32(moov, mvhd.start + (wide ? 20 : 12));
    const double duration = wide ? double(u64(moov, mvhd.start + 24)) : double(u32(moov, mvhd.start + 16));
    return timescale > 0.0 ? duration / timescale : 0.0;
}

// Where the data samples of an MP4 are, and the length of its video. False, with *error, when
// it is no MP4 or holds no data track.
bool readIndex(QIODevice *device, QVector<Sample> *samples, double *length, QString *error)
{
    // the index of the file: among its outermost boxes, wherever the camera put it
    QByteArray moov;
    qint64 at = 0;
    while (device->seek(at))
        {
            const QByteArray header = device->read(16);
            if (header.size() < 8)
                {
                    break;
                }
            qint64 size = u32(header, 0);
            qint64 headerSize = 8;
            if (size == 1 && header.size() >= 16)
                {
                    size = qint64(u64(header, 8));
                    headerSize = 16;
                }
            else if (size == 0)
                {
                    size = device->size() - at;
                }
            if (size < headerSize)
                {
                    break;
                }
            if (u32(header, 4) == fourcc("moov") && size < (qint64(1) << 30))
                {
                    device->seek(at + headerSize);
                    moov = device->read(size - headerSize);
                    break;
                }
            at += size;
        }
    if (moov.isEmpty())
        {
            *error = QCoreApplication::translate("GpmfImporter", "Not a video file this program can read data from.");
            return false;
        }
    *length = movieLength(moov);
    *samples = dataSamples(moov);
    if (samples->isEmpty())
        {
            *error = QCoreApplication::translate("GpmfImporter", "The video holds no data of its own. Only GoPro cameras write positions into their videos.");
            return false;
        }
    return true;
}

// The data samples of an MP4 and the length of its video, as readIndex().
bool readPayloads(QIODevice *device, QVector<GpmfImporter::Payload> *payloads, double *length, QString *error)
{
    QVector<Sample> samples;
    if (!readIndex(device, &samples, length, error))
        {
            return false;
        }
    for (const Sample &sample : samples)
        {
            if (sample.size <= 0 || sample.size > (1 << 24) || !device->seek(sample.offset))
                {
                    continue;
                }
            payloads->append({sample.start, sample.duration, device->read(sample.size)});
        }
    return true;
}

bool readFile(const QString &path, QVector<GpmfImporter::Payload> *payloads, double *length, QString *error)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly))
        {
            *error = QCoreApplication::translate("GpmfImporter", "Cannot open %1: %2").arg(path, file.errorString());
            return false;
        }
    return readPayloads(&file, payloads, length, error);
}

TelemetrySessionPtr sessionOf(const QVector<GpmfImporter::Payload> &payloads, QString *error)
{
    const TelemetrySessionPtr session = GpmfImporter::fromPayloads(payloads);
    if (!session && error)
        {
            *error = QCoreApplication::translate("GpmfImporter", "The camera had no satellite fix while this video was recorded: there are no positions in it.");
        }
    return session;
}
}

TelemetrySessionPtr GpmfImporter::load(const QString &path, QString *error)
{
    QVector<Payload> payloads;
    double length = 0.0;
    QString problem;
    const bool readable = readFile(path, &payloads, &length, &problem);
    // A long recording is split into chapters of about 4 GB. Its data goes on in the next
    // ones, and a video joined from them has none of its own.
    const QStringList chapters = VideoJoin::chaptersFrom(path);
    const bool chapter = !chapters.isEmpty() && QFileInfo(chapters.first()) == QFileInfo(path);
    const bool fromChapters = chapter ? chapters.size() > 1 : !chapters.isEmpty() && !readable;
    if (!fromChapters)
        {
            if (!readable)
                {
                    if (error)
                        {
                            *error = problem;
                        }
                    return nullptr;
                }
            return sessionOf(payloads, error);
        }
    // each chapter where the one before ends
    QVector<Payload> all;
    double offset = 0.0;
    for (const QString &file : chapters)
        {
            QVector<Payload> part;
            double partLength = 0.0;
            if (!readFile(file, &part, &partLength, &problem))
                {
                    if (error)
                        {
                            *error = QString("%1: %2").arg(QFileInfo(file).fileName(), problem);
                        }
                    return nullptr;
                }
            for (Payload &payload : part)
                {
                    payload.start += offset;
                    all.append(payload);
                }
            // a file that does not say its length: its data ends with it
            offset += partLength > 0.0 ? partLength
                      : part.isEmpty() ? 0.0 : part.last().start + part.last().duration - offset;
        }
    const TelemetrySessionPtr read = sessionOf(all, error);
    if (!read)
        {
            return nullptr;
        }
    auto session = std::make_shared<TelemetrySession>(*read);
    session->setSourceInfo(QCoreApplication::translate("GpmfImporter", "GoPro, %n chapter(s) from %1", nullptr, int(chapters.size()))
                           .arg(QFileInfo(chapters.first()).fileName()));
    return session;
}

bool GpmfImporter::cameraClock(const QString &path, QDateTime *utc, double *videoTime)
{
    QFile file(path);
    QVector<Sample> samples;
    double length = 0.0;
    QString error;
    if (!file.open(QIODevice::ReadOnly) || !readIndex(&file, &samples, &length, &error))
        {
            return false;
        }
    Reading reading;
    for (const Sample &sample : std::as_const(samples))
        {
            if (sample.size <= 0 || sample.size > (1 << 24) || !file.seek(sample.offset))
                {
                    continue;
                }
            const Payload payload{sample.start, sample.duration, file.read(sample.size)};
            readRecords(payload.data, 0, payload.data.size(), payload, Stream(), &reading);
            if (reading.firstUtc.isValid())
                {
                    *utc = reading.firstUtc;
                    *videoTime = reading.firstUtcTime;
                    return true;
                }
        }
    return false;
}

TelemetrySessionPtr GpmfImporter::read(QIODevice *device, QString *error)
{
    QVector<Payload> payloads;
    double length = 0.0;
    QString problem;
    if (!readPayloads(device, &payloads, &length, &problem))
        {
            if (error)
                {
                    *error = problem;
                }
            return nullptr;
        }
    return sessionOf(payloads, error);
}
