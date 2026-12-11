#include "telemetry/channelids.h"
#include "telemetry/dataedits.h"
#include "maps/terrain.h"
#include "maps/tilestore.h"
#include "telemetry/derivedchannels.h"
#include "telemetry/gpmfimporter.h"
#include "telemetry/gears.h"
#include "telemetry/hiddenends.h"
#include "telemetry/powerestimate.h"
#include "weather/weather.h"

#include <QtTest>

#include <array>
#include <cmath>

class TestDerived : public QObject
{
    Q_OBJECT

private:
    static constexpr double kPi = 3.14159265358979323846;
    static constexpr double kMetersPerDegree = 6371008.8 * kPi / 180.0;

    // Positions along `place` (seconds -> north and east meters), sampled every `step` s.
    template <typename Place>
    static std::shared_ptr<TelemetrySession> ride(double seconds, double step, Place place, bool elevation = false)
    {
        auto session = std::make_shared<TelemetrySession>();
        Channel &lat = session->channelForWriting(ChannelId::PositionLat, "deg");
        Channel &lon = session->channelForWriting(ChannelId::PositionLon, "deg");
        Channel *alt = elevation ? &session->channelForWriting(ChannelId::Elevation, "m") : nullptr;
        const double lat0 = 49.0;
        for (double t = 0.0; t <= seconds + 1e-9; t += step)
            {
                const QPointF p = place(t);   // x north, y east
                lat.append(t, lat0 + p.x() / kMetersPerDegree);
                lon.append(t, 28.0 + p.y() / (kMetersPerDegree * std::cos(lat0 * kPi / 180.0)));
                if (alt)
                    {
                        alt->append(t, 200.0 + p.x() * 0.05);   // 5 % up, northwards
                    }
            }
        return session;
    }

    static double at(const TelemetrySessionPtr &s, const char *id, double t)
    {
        const Channel *c = s->channel(id);
        return c ? c->valueAt(t) : NAN;
    }

    // A ride with speeding up, slowing down and turns both ways, sampled as a GoPro does:
    // positions and speed 18 times a second, its motion sensors in axes of its own.
    // `axes`: the vehicle's forward, right and up as the camera's x, y and z see them.
    struct Truth
    {
        QVector<double> t, forwards, sideways, lean;
    };
    // `leans`: on a motorcycle, leaning into the turns with it.
    static std::shared_ptr<TelemetrySession> cameraRide(const std::array<std::array<double, 3>, 3> &axes, Truth *truth,
                                                        bool leans, bool sensorsOfAnotherRide = false)
    {
        const double g = 9.80665;
        auto session = std::make_shared<TelemetrySession>();
        Channel &lat = session->channelForWriting(ChannelId::PositionLat, "deg");
        Channel &lon = session->channelForWriting(ChannelId::PositionLon, "deg");
        Channel &speed = session->channelForWriting(ChannelId::Speed, "m/s");
        Channel *accel[3] = {&session->channelForWriting(ChannelId::AccelX, "m/s2"),
                             &session->channelForWriting(ChannelId::AccelY, "m/s2"),
                             &session->channelForWriting(ChannelId::AccelZ, "m/s2")};
        Channel *gyro[3] = {&session->channelForWriting(ChannelId::GyroX, "deg/s"),
                            &session->channelForWriting(ChannelId::GyroY, "deg/s"),
                            &session->channelForWriting(ChannelId::GyroZ, "deg/s")};
        const double dt = 1.0 / 18.0;
        double north = 0.0, east = 0.0, heading = 0.0, previousLean = 0.0;
        for (int i = 0; i * dt <= 180.0; ++i)
            {
                const double t = i * dt;
                const double v = 12.0 + 4.0 * std::sin(0.25 * t);
                const double dv = 1.0 * std::cos(0.25 * t);
                const double turn = 0.2 * std::sin(0.11 * t);         // rad/s, + clockwise: to the right
                north += v * std::cos(heading) * dt;
                east += v * std::sin(heading) * dt;
                heading += turn * dt;
                lat.append(t, 49.0 + north / kMetersPerDegree);
                lon.append(t, 28.0 + east / (kMetersPerDegree * std::cos(49.0 * kPi / 180.0)));
                speed.append(t, v);
                const double lean = std::atan(v * turn / g) * 180.0 / kPi;
                truth->t << t;
                truth->forwards << dv / g;
                truth->sideways << v * turn / g;
                truth->lean << lean;
                // what moves the sensors, in level axes: forward, right, up
                double felt[3] = {dv, v * turn, g};
                const double rollRate = leans ? (lean - previousLean) / dt : 0.0;
                const double rotation[3] = {rollRate, 0.0, -turn * 180.0 / kPi};
                previousLean = lean;
                if (sensorsOfAnotherRide)
                    {
                        felt[0] = 1.5 * std::sin(1.7 * t);
                        felt[1] = 1.5 * std::cos(0.9 * t);
                    }
                // the camera's forward, right and up in level axes: leaning, its right dips and its
                // up tilts towards the turn
                const double phi = leans ? lean * kPi / 180.0 : 0.0;
                const double basis[3][3] = {{1, 0, 0}, {0, std::cos(phi), -std::sin(phi)}, {0, std::sin(phi), std::cos(phi)}};
                for (int axis = 0; axis < 3; ++axis)
                    {
                        double a = 0.0, w = 0.0;
                        for (int k = 0; k < 3; ++k)
                            {
                                for (int c = 0; c < 3; ++c)
                                    {
                                        a += axes[axis][k] * basis[k][c] * felt[c];
                                        w += axes[axis][k] * basis[k][c] * rotation[c];
                                    }
                            }
                        // and the shaking of the road
                        accel[axis]->append(t, a + 2.0 * std::sin(97.0 * t + axis));
                        gyro[axis]->append(t, w);
                    }
            }
        return session;
    }

    // The root mean square of what a channel says against the truth, after the first 10 s.
    static double error(const TelemetrySessionPtr &s, const char *id, const Truth &truth, const QVector<double> &want)
    {
        double sum = 0.0;
        int n = 0;
        for (int i = 0; i < truth.t.size(); ++i)
            {
                if (truth.t.at(i) > 10.0 && truth.t.at(i) < 175.0)
                    {
                        const double d = at(s, id, truth.t.at(i)) - want.at(i);
                        sum += d * d;
                        ++n;
                    }
            }
        return std::sqrt(sum / n);
    }

private slots:
    void gForcesFromACamerasSensors_data()
    {
        QTest::addColumn<bool>("mirrored");
        QTest::addColumn<bool>("leans");
        QTest::newRow("car") << false << false;
        QTest::newRow("car, mirrored axes") << true << false;
        QTest::newRow("motorcycle") << false << true;
        QTest::newRow("motorcycle, mirrored axes") << true << true;
    }

    void gForcesFromACamerasSensors()
    {
        QFETCH(bool, mirrored);
        QFETCH(bool, leans);
        // mounted on its side: its x points up, its y backwards, its z to the right (or left)
        const double side = mirrored ? -1.0 : 1.0;
        const std::array<std::array<double, 3>, 3> axes{{{0, 0, 1}, {-1, 0, 0}, {0, side, 0}}};
        Truth truth;
        const TelemetrySessionPtr session = DerivedChannels::complete(cameraRide(axes, &truth, leans));
        const double forwards = error(session, ChannelId::GForceLongitudinal, truth, truth.forwards);
        const double sideways = error(session, ChannelId::GForceLateral, truth, truth.sideways);
        QVERIFY2(forwards < 0.03, qPrintable(QString::number(forwards)));
        QVERIFY2(sideways < 0.03, qPrintable(QString::number(sideways)));
        QVERIFY(std::fabs(at(session, ChannelId::GForceVertical, 60.0) - 1.0) < 0.05);
        // a lean only from a camera that leans
        QCOMPARE(session->hasChannel(ChannelId::LeanAngle), leans);
        if (leans)
            {
                const double lean = error(session, ChannelId::LeanAngle, truth, truth.lean);
                QVERIFY2(lean < 2.0, qPrintable(QString::number(lean)));
                // the right way round: to the right in a right turn
                QVERIFY(at(session, ChannelId::LeanAngle, 14.0) > 5.0);
            }

        // sensors that have nothing to do with the ride: the G-forces of the GPS stay
        Truth other;
        const TelemetrySessionPtr unmatched = DerivedChannels::complete(cameraRide(axes, &other, leans, true));
        QVERIFY(!unmatched->hasChannel(ChannelId::LeanAngle));
        QVERIFY(!unmatched->hasChannel(ChannelId::GForceVertical));
        QVERIFY(error(unmatched, ChannelId::GForceLongitudinal, other, other.forwards) < 0.05);
    }

    // A camera that had no satellite fix: its sensors alone, the GPS gone
    void gForcesWithoutAFix_data()
    {
        QTest::addColumn<bool>("mirrored");
        QTest::addColumn<bool>("leans");
        QTest::newRow("car") << false << false;
        QTest::newRow("car, mirrored axes") << true << false;
        QTest::newRow("motorcycle") << false << true;
    }

    void gForcesWithoutAFix()
    {
        QFETCH(bool, mirrored);
        QFETCH(bool, leans);
        const double side = mirrored ? -1.0 : 1.0;
        const std::array<std::array<double, 3>, 3> axes{{{0, 0, 1}, {-1, 0, 0}, {0, side, 0}}};
        Truth truth;
        auto ride = cameraRide(axes, &truth, leans);
        for (const char *id : {ChannelId::PositionLat, ChannelId::PositionLon, ChannelId::Speed})
            {
                ride->removeChannel(id);
            }
        const TelemetrySessionPtr session = DerivedChannels::complete(ride);
        if (leans)
            {
                // leaning into the turns it hardly feels them: nothing to line the axes up with
                QVERIFY(!session->hasChannel(ChannelId::GForceLateral));
                return;
            }
        const double sideways = error(session, ChannelId::GForceLateral, truth, truth.sideways);
        QVERIFY2(sideways < 0.03, qPrintable(QString::number(sideways)));
        QVERIFY(std::fabs(at(session, ChannelId::GForceVertical, 60.0) - 1.0) < 0.05);
        // this ride speeds up as hard as it brakes, so which way is ahead is a guess here
        QVector<double> backwards;
        for (const double f : std::as_const(truth.forwards))
            {
                backwards << -f;
            }
        const double forwards = std::min(error(session, ChannelId::GForceLongitudinal, truth, truth.forwards),
                                         error(session, ChannelId::GForceLongitudinal, truth, backwards));
        QVERIFY2(forwards < 0.03, qPrintable(QString::number(forwards)));
    }

    // Optional: RTV_GOPRO_SAMPLE=/path/to/gopro.mp4 (one with a satellite fix): the G-forces
    // worked out without the GPS against those with it.
    void gForcesWithoutAFixAgainstTheGps()
    {
        const QString sample = qEnvironmentVariable("RTV_GOPRO_SAMPLE");
        if (sample.isEmpty())
            {
                QSKIP("RTV_GOPRO_SAMPLE is not set");
            }
        QString error;
        const TelemetrySessionPtr recorded = GpmfImporter::load(sample, &error);
        QVERIFY2(recorded, qPrintable(error));
        const TelemetrySessionPtr withGps = DerivedChannels::complete(recorded);
        auto stripped = std::make_shared<TelemetrySession>(*recorded);
        for (const char *id : {ChannelId::PositionLat, ChannelId::PositionLon, ChannelId::Speed, ChannelId::Elevation})
            {
                stripped->removeChannel(id);
            }
        const TelemetrySessionPtr alone = DerivedChannels::complete(stripped);
        for (const char *id : {ChannelId::GForceLateral, ChannelId::GForceLongitudinal})
            {
                const Channel *a = withGps->channel(id);
                const Channel *b = alone->channel(id);
                QVERIFY2(a, id);
                if (!b)
                    {
                        qInfo() << id << "not worked out without the GPS";
                        continue;
                    }
                double sab = 0, saa = 0, sbb = 0, sa = 0, sb = 0;
                int n = 0;
                for (double t = a->startTime() + 2.0; t < a->endTime() - 2.0; t += 0.1)
                    {
                        const double x = a->valueAt(t);
                        const double y = b->valueAt(t);
                        if (std::isfinite(x) && std::isfinite(y))
                            {
                                sab += x * y; saa += x * x; sbb += y * y; sa += x; sb += y; ++n;
                            }
                    }
                const double r = (sab - sa * sb / n) / std::sqrt((saa - sa * sa / n) * (sbb - sb * sb / n));
                qInfo() << id << "correlation with the GPS's" << r;
            }
    }

    void editTakesOutAGlitch()
    {
        // north at 10 m/s, with one position 300 m off to the east at 50 s
        auto recorded = ride(100.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); });
        auto raw = std::make_shared<TelemetrySession>(*recorded);
        {
            Channel lat = *raw->channel(ChannelId::PositionLat);
            Channel lon = *raw->channel(ChannelId::PositionLon);
            raw->removeChannel(ChannelId::PositionLat);
            raw->removeChannel(ChannelId::PositionLon);
            Channel &la = raw->channelForWriting(ChannelId::PositionLat, "deg");
            Channel &lo = raw->channelForWriting(ChannelId::PositionLon, "deg");
            for (int i = 0; i < lat.count(); ++i)
                {
                    la.append(lat.timeAt(i), lat.valueAtIndex(i));
                    lo.append(lon.timeAt(i), lon.valueAtIndex(i) + (lat.timeAt(i) == 50.0 ? 0.004 : 0.0));
                }
        }
        const double glitched = at(DerivedChannels::complete(raw), ChannelId::Speed, 50.0);
        QVERIFY2(std::fabs(glitched - 10.0) > 3.0, qPrintable(QString::number(glitched)));
        // an edit of the latitude takes the longitude with it
        const QVector<DataEdit> edits{{ChannelId::PositionLat, 49.5, 50.5}};
        const TelemetrySessionPtr edited = DataEdits::apply(raw, edits);
        QCOMPARE(edited->channel(ChannelId::PositionLon)->count(), raw->channel(ChannelId::PositionLon)->count() - 1);
        QCOMPARE(raw->channel(ChannelId::PositionLon)->count(), 101);   // the recording is not touched
        const double fixed = at(DerivedChannels::complete(edited), ChannelId::Speed, 50.0);
        QVERIFY2(std::fabs(fixed - 10.0) < 0.5, qPrintable(QString::number(fixed)));
        QCOMPARE(DataEdits::apply(raw, {}), TelemetrySessionPtr(raw));
        QVERIFY(DataEdits::restored(edits, ChannelId::PositionLon, 40.0, 60.0).isEmpty());
        QCOMPARE(DataEdits::restored(edits, ChannelId::Speed, 40.0, 60.0).size(), 1);
    }

    void straightClimb()
    {
        // north at 10 m/s for 5 minutes, climbing 5 %
        const TelemetrySessionPtr original = ride(300.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); }, true);
        const TelemetrySessionPtr s = DerivedChannels::complete(original);
        QVERIFY(s != original);
        QVERIFY(!original->channel(ChannelId::Distance));     // the original is left alone
        const QStringList derived = s->derivedChannels();
        for (const char *id : {ChannelId::Distance, ChannelId::Speed, ChannelId::Heading, ChannelId::Grade,
                               ChannelId::GradeAngle, ChannelId::TotalAscent, ChannelId::TotalDescent,
                               ChannelId::VerticalSpeed, ChannelId::GForceLongitudinal, ChannelId::GForceLateral})
            {
                QVERIFY2(derived.contains(id), id);
            }
        QVERIFY(std::fabs(at(s, ChannelId::Distance, 300.0) - 3000.0) < 3.0);
        QVERIFY(std::fabs(at(s, ChannelId::Speed, 150.0) - 10.0) < 0.05);
        const double heading = at(s, ChannelId::Heading, 150.0);
        QVERIFY2(heading < 0.5 || heading > 359.5, qPrintable(QString::number(heading)));
        QVERIFY(std::fabs(at(s, ChannelId::Grade, 150.0) - 5.0) < 0.1);
        QVERIFY(std::fabs(at(s, ChannelId::GradeAngle, 150.0) - std::atan(0.05) * 180.0 / kPi) < 0.1);
        QVERIFY(std::fabs(at(s, ChannelId::VerticalSpeed, 150.0) - 0.5) < 0.02);
        QVERIFY(std::fabs(at(s, ChannelId::TotalAscent, 300.0) - 150.0) < 3.0);
        QCOMPARE(at(s, ChannelId::TotalDescent, 300.0), 0.0);
        QVERIFY(std::fabs(at(s, ChannelId::HeightAboveStart, 150.0) - 75.0) < 2.0);
        QVERIFY(std::fabs(at(s, ChannelId::DistanceFromStart, 300.0) - 3000.0) < 3.0);
        QVERIFY(std::fabs(at(s, ChannelId::GForceLongitudinal, 150.0)) < 0.01);
        QVERIFY(std::fabs(at(s, ChannelId::GForceLateral, 150.0)) < 0.01);
        QCOMPARE(s->channel(ChannelId::Grade)->unit(), QString("%"));
        // the small sums: 10 m/s is 100 s to the kilometer; from 200 m up to 350 m, 3 km in all
        QCOMPARE(at(s, ChannelId::ElapsedTime, 150.0), 150.0);
        QVERIFY(std::fabs(at(s, ChannelId::Pace, 150.0) - 100.0) < 0.5);
        QVERIFY(std::fabs(at(s, ChannelId::ElevationMax, 10.0) - 350.0) < 0.5);
        QVERIFY(std::fabs(at(s, ChannelId::ElevationMin, 290.0) - 200.0) < 0.5);
        QVERIFY(std::fabs(at(s, ChannelId::DistanceTotal, 10.0) - 3000.0) < 3.0);
        QCOMPARE(at(s, ChannelId::FallingSpeed, 150.0), 0.0);
        QVERIFY(!s->channel(ChannelId::GlideRatio));          // never going down
        QVERIFY(std::fabs(at(s, ChannelId::Braking, 150.0)) < 0.01);
    }

    void elevationFromTheTerrain()
    {
        // tiles of a terrain where the height is 300 m and rises a meter with every pixel east
        QTemporaryDir dir;
        TileStore *store = TileStore::terrain();
        store->setFolder(dir.path());
        const double world = 256.0 * 4096.0;
        const int tileX = int((28.0 + 180.0) / 360.0 * 4096.0);
        const int tileY = int((180.0 - TileStore::mercatorLatitude(49.0)) / 360.0 * 4096.0);
        auto write = [&](int x, int y)
        {
            QImage tile(256, 256, QImage::Format_RGB32);
            for (int px = 0; px < 256; ++px)
                {
                    const int coded = 300 + (x - tileX) * 256 + px + 32768;
                    for (int py = 0; py < 256; ++py)
                        {
                            tile.setPixel(px, py, qRgb(coded / 256, coded % 256, 0));
                        }
                }
            const QString path = store->tilePath(12, x, y);
            QVERIFY(QDir().mkpath(QFileInfo(path).path()));
            QVERIFY(tile.save(path));
        };
        // a ride north from the middle of a tile's width: 3 km is about 170 pixels, into the tile above
        const double lon0 = (tileX + 0.5) * 256.0 / world * 360.0 - 180.0;
        auto make = [&](bool elevation)
        {
            auto session = ride(300.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); }, elevation);
            auto moved = std::make_shared<TelemetrySession>();
            Channel &lat = moved->channelForWriting(ChannelId::PositionLat, "deg");
            Channel &lon = moved->channelForWriting(ChannelId::PositionLon, "deg");
            const Channel *from = session->channel(ChannelId::PositionLat);
            for (int i = 0; i < from->count(); ++i)
                {
                    lat.append(from->timeAt(i), from->valueAtIndex(i));
                    lon.append(from->timeAt(i), lon0);
                }
            if (elevation)
                {
                    Channel &alt = moved->channelForWriting(ChannelId::Elevation, "m");
                    alt.append(0.0, 1000.0);
                    alt.append(300.0, 1000.0);
                }
            return moved;
        };
        const TelemetrySessionPtr bare = make(false);

        // nothing on disk yet: left alone, and said to be waiting
        bool waiting = false;
        QCOMPARE(Terrain::apply(bare, Terrain::WhenMissing, &waiting), bare);
        QVERIFY(waiting);
        for (int y = tileY - 1; y <= tileY + 1; ++y)
            {
                write(tileX, y);
            }
        // half way between pixels 127 and 128 of the tile: 427.5 m, all the way north
        double height = 0.0;
        QVERIFY(Terrain::elevationAt(49.0, lon0, &height));
        QVERIFY2(std::fabs(height - 427.5) < 0.01, qPrintable(QString::number(height)));
        const TelemetrySessionPtr filled = Terrain::apply(bare, Terrain::WhenMissing, &waiting);
        QVERIFY(!waiting);
        QVERIFY(filled != bare);
        QVERIFY(std::fabs(at(filled, ChannelId::Elevation, 150.0) - 427.5) < 0.01);
        QVERIFY(filled->derivedChannels().contains(ChannelId::Elevation));
        QCOMPARE(Terrain::apply(bare, Terrain::Never), bare);
        // a recorded elevation stays unless the terrain is asked for
        const TelemetrySessionPtr recorded = make(true);
        QCOMPARE(Terrain::apply(recorded, Terrain::WhenMissing), recorded);
        QVERIFY(std::fabs(at(Terrain::apply(recorded, Terrain::Always), ChannelId::Elevation, 150.0) - 427.5) < 0.01);
        store->setFolder(dir.filePath("none"));
    }

    void powerAveragedOverTheLastSeconds()
    {
        // 100 W for a minute, then 400 W
        const auto original = ride(120.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); });
        Channel &power = original->channelForWriting(ChannelId::Power, "W");
        for (int t = 0; t <= 120; ++t)
            {
                power.append(t, t < 60 ? 100.0 : 400.0);
            }
        const TelemetrySessionPtr s = DerivedChannels::complete(original);
        QCOMPARE(at(s, ChannelId::Power3s, 50.0), 100.0);
        QCOMPARE(at(s, ChannelId::Power30s, 50.0), 100.0);
        // three seconds on the short one has caught up, the long one is a tenth of the way
        QCOMPARE(at(s, ChannelId::Power3s, 63.0), 400.0);
        QVERIFY(std::fabs(at(s, ChannelId::Power30s, 63.0) - (100.0 + 300.0 * 4.0 / 30.0)) < 11.0);
        QCOMPARE(at(s, ChannelId::Power30s, 100.0), 400.0);
    }

    void circleGivesSidewaysG()
    {
        // clockwise (a right turn) round a 50 m circle at 15 m/s: v^2/r = 4.5 m/s^2
        const double r = 50.0;
        const double w = 15.0 / r;
        const TelemetrySessionPtr s = DerivedChannels::complete(
                                          ride(120.0, 0.1, [=](double t) { return QPointF(r * std::cos(w * t), r * std::sin(w * t)); }));
        const double g = at(s, ChannelId::GForceLateral, 60.0);
        QVERIFY2(std::fabs(g - 4.5 / 9.80665) < 0.03, qPrintable(QString::number(g)));
        QVERIFY(std::fabs(at(s, ChannelId::GForceLongitudinal, 60.0)) < 0.02);
        // counter-clockwise: to the left
        const TelemetrySessionPtr left = DerivedChannels::complete(
                                             ride(120.0, 0.1, [=](double t) { return QPointF(r * std::cos(w * t), -r * std::sin(w * t)); }));
        QVERIFY(std::fabs(at(left, ChannelId::GForceLateral, 60.0) + 4.5 / 9.80665) < 0.03);
    }

    void brakingGivesForwardG()
    {
        // 20 m/s, braking at 5 m/s^2 from 10 s until standing at 14 s
        auto position = [](double t)
        {
            if (t < 10.0)
                {
                    return QPointF(20.0 * t, 0.0);
                }
            const double b = std::min(t - 10.0, 4.0);
            return QPointF(200.0 + 20.0 * b - 2.5 * b * b, 0.0);
        };
        const TelemetrySessionPtr s = DerivedChannels::complete(ride(30.0, 0.1, position));
        const double g = at(s, ChannelId::GForceLongitudinal, 12.0);
        QVERIFY2(std::fabs(g + 5.0 / 9.80665) < 0.05, qPrintable(QString::number(g)));
        // standing still: no heading change, no sideways g
        QCOMPARE(at(s, ChannelId::GForceLateral, 25.0), 0.0);
        QVERIFY(at(s, ChannelId::Speed, 25.0) < 0.1);
    }

    void recordedChannelsAreKeptAndPausesSkipped()
    {
        auto session = ride(100.0, 1.0, [](double t) { return QPointF(5.0 * t, 0.0); }, true);
        Channel &grade = session->channelForWriting(ChannelId::Grade, "%");
        grade.append(0.0, 1.0);
        grade.append(100.0, 1.0);
        session->addPause({40.0, 60.0});
        const TelemetrySessionPtr s = DerivedChannels::complete(session);
        QVERIFY(!s->derivedChannels().contains(ChannelId::Grade));
        QCOMPARE(at(s, ChannelId::Grade, 50.0), 1.0);
        // the angle comes from the recorded grade
        QVERIFY(std::fabs(at(s, ChannelId::GradeAngle, 20.0) - std::atan(0.01) * 180.0 / kPi) < 1e-6);
        // nothing worked out inside the pause
        const Channel *vertical = s->channel(ChannelId::VerticalSpeed);
        for (int i = 0; i < vertical->count(); ++i)
            {
                QVERIFY(vertical->timeAt(i) <= 40.0 || vertical->timeAt(i) >= 60.0);
            }
    }

    void nothingToAdd()
    {
        auto session = std::make_shared<TelemetrySession>();
        Channel &hr = session->channelForWriting(ChannelId::HeartRate, "bpm");
        hr.append(0.0, 100.0);
        hr.append(1.0, 110.0);
        const TelemetrySessionPtr same = session;
        QCOMPARE(DerivedChannels::complete(same), same);
        QCOMPARE(DerivedChannels::complete(nullptr), TelemetrySessionPtr());
    }

    // The route's start and end left off the gauges: positions within 400 m of the first and
    // the last point, as the crow flies, are gone; standing at the door with the GPS wandering
    // does not end the hidden stretch sooner.
    void startAndEndHidden()
    {
        // 100 s at the door, the fix wandering a few meters, then 10 m/s north for 6 km
        const TelemetrySessionPtr s = ride(700.0, 1.0, [](double t)
        {
            return t < 100.0 ? QPointF(4.0 * std::sin(t), 4.0 * std::cos(t * 1.3)) : QPointF((t - 100.0) * 10.0, 0.0);
        });
        const HiddenEnds ends;
        QVERIFY(ends.on);
        QCOMPARE(ends.meters, 400.0);
        const HiddenEnds::Stretches hidden = ends.stretches(*s);
        QCOMPARE(hidden.startFrom, 0.0);
        QVERIFY2(std::abs(hidden.startTo - 140.0) <= 1.0, qPrintable(QString::number(hidden.startTo)));
        QVERIFY2(std::abs(hidden.endFrom - 660.0) <= 1.0, qPrintable(QString::number(hidden.endFrom)));
        QCOMPARE(hidden.endTo, 700.0);
        const TelemetrySessionPtr shown = ends.apply(s);
        const Channel *lat = shown->channel(ChannelId::PositionLat);
        const Channel *lon = shown->channel(ChannelId::PositionLon);
        bool ok = true;
        lat->valueAt(50.0, &ok);
        QVERIFY(!ok);
        lon->valueAt(139.0, &ok);
        QVERIFY(!ok);
        lat->valueAt(141.0, &ok);
        QVERIFY(ok);
        lat->valueAt(400.0, &ok);
        QVERIFY(ok);
        lon->valueAt(680.0, &ok);
        QVERIFY(!ok);
        // the original is as it was
        s->channel(ChannelId::PositionLat)->valueAt(50.0, &ok);
        QVERIFY(ok);

        // off, or nothing to hide: the same data
        QCOMPARE(HiddenEnds({false, 400.0}).apply(s), s);
        // a ride never 400 m from where it began: no route at all
        const TelemetrySessionPtr round = ride(300.0, 1.0, [](double t)
        {
            return QPointF(150.0 * std::sin(t / 30.0), 150.0 * (1.0 - std::cos(t / 30.0)));
        });
        QVERIFY(ends.apply(round)->channel(ChannelId::PositionLat)->isEmpty());
        // a shorter distance shows more of it
        QVERIFY(HiddenEnds({true, 100.0}).stretches(*s).startTo < hidden.startTo);

        // the video of them cut too, placed by the sync: data time = video time + 30 s
        const SyncMap sync(30.0);
        const QVector<TimeRange> cuts = ends.videoCuts(hidden, sync, 700.0);
        QCOMPARE(cuts.size(), 2);
        QCOMPARE(cuts.at(0).start, 0.0);   // the data's first 30 s are before the video
        QVERIFY(std::abs(cuts.at(0).end - 110.0) <= 1.0);
        QVERIFY(std::abs(cuts.at(1).start - 630.0) <= 1.0);
        QCOMPARE(cuts.at(1).end, 670.0);
        // a video that ends before the ride does: only the start is cut
        QCOMPARE(ends.videoCuts(hidden, sync, 600.0).size(), 1);
        // joined with the user's own, which stay
        const QVector<TimeRange> all = ends.withVideoCuts({{50.0, 200.0}, {300.0, 310.0}}, hidden, sync, 700.0);
        QCOMPARE(all.size(), 3);
        QCOMPARE(all.at(0).start, 0.0);
        QCOMPARE(all.at(0).end, 200.0);
        QCOMPARE(all.at(1), TimeRange({300.0, 310.0}));
        QVERIFY(std::abs(all.at(2).start - 630.0) <= 1.0);
        QCOMPARE(all.at(2).end, 670.0);
        // not wanted: the video stays whole
        QVERIFY(HiddenEnds({true, 400.0, false}).videoCuts(hidden, sync, 600.0).isEmpty());
    }

    void glitchesAreNotDistance()
    {
        // one position 5 km off for a second
        const TelemetrySessionPtr s = DerivedChannels::complete(ride(100.0, 1.0, [](double t)
        {
            return QPointF(t == 50.0 ? 5000.0 : 10.0 * t, 0.0);
        }));
        QVERIFY(at(s, ChannelId::Distance, 100.0) < 1100.0);
    }

    void powerOnTheFlat()
    {
        // 10 m/s north on level ground, 85 kg in all
        const TelemetrySessionPtr flat = DerivedChannels::complete(ride(300.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); }));
        PowerEstimate::Rider rider;
        QCOMPARE(PowerEstimate::apply(flat, rider), flat);   // off until switched on
        rider.enabled = true;
        rider.tires = PowerEstimate::OwnValue;
        rider.crr = 0.005;
        rider.position = PowerEstimate::OwnValue;
        rider.cda = 0.36;
        rider.drivetrainLoss = 0.0;
        const TelemetrySessionPtr powered = PowerEstimate::apply(flat, rider);
        // 0.5 * 1.225 * 0.36 * 10^3 of air and 85 * 9.80665 * 0.005 * 10 of rolling
        const double expected = 220.5 + 41.7;
        const double watts = at(powered, ChannelId::Power, 150.0);
        QVERIFY2(std::fabs(watts - expected) < 8.0, qPrintable(QString::number(watts)));
        QVERIFY(powered->derivedChannels().contains(ChannelId::Power));
        // a loss in the drivetrain asks for more at the cranks
        rider.drivetrainLoss = 10.0;
        QVERIFY(std::fabs(at(PowerEstimate::apply(flat, rider), ChannelId::Power, 150.0) - watts / 0.9) < 1.0);
    }

    void powerOnAClimbAndADescent()
    {
        PowerEstimate::Rider rider;
        rider.enabled = true;
        rider.drivetrainLoss = 0.0;
        // 5 m/s up 5 %: 85 * 9.80665 * 0.05 * 5 of climbing over the flat's
        const TelemetrySessionPtr up = DerivedChannels::complete(
                                           ride(300.0, 1.0, [](double t) { return QPointF(5.0 * t, 0.0); }, true));
        const TelemetrySessionPtr level = DerivedChannels::complete(
                                              ride(300.0, 1.0, [](double t) { return QPointF(5.0 * t, 0.0); }));
        const double climbing = at(PowerEstimate::apply(up, rider), ChannelId::Power, 150.0)
                                - at(PowerEstimate::apply(level, rider), ChannelId::Power, 150.0);
        QVERIFY2(std::fabs(climbing - 208.0) < 15.0, qPrintable(QString::number(climbing)));
        // rolling down the same hill takes nothing
        auto downhill = ride(300.0, 1.0, [](double t) { return QPointF(-5.0 * t, 0.0); }, true);
        const TelemetrySessionPtr down = DerivedChannels::complete(downhill);
        QCOMPARE(at(PowerEstimate::apply(down, rider), ChannelId::Power, 150.0), 0.0);
        // ... but turning the cranks there costs what the drivetrain takes by itself: a few watts
        Channel &cadence = downhill->channelForWriting(ChannelId::Cadence, "rpm");
        cadence.append(0.0, 90.0);
        cadence.append(300.0, 90.0);
        const double spinning = at(PowerEstimate::apply(DerivedChannels::complete(downhill), rider), ChannelId::Power, 150.0);
        QVERIFY2(spinning > 3.0 && spinning < 6.0, qPrintable(QString::number(spinning)));
    }

    void surfacesRollHarder()
    {
        // 5 m/s on the flat; from 500 m to 1000 m on a surface that rolls three times as hard
        const TelemetrySessionPtr flat = DerivedChannels::complete(ride(300.0, 1.0, [](double t) { return QPointF(5.0 * t, 0.0); }));
        PowerEstimate::Rider rider;
        rider.enabled = true;
        rider.drivetrainLoss = 0.0;
        const QVector<SurfaceStretch> surfaces{{500.0, 1000.0, "Loose gravel", 3.0}};
        const TelemetrySessionPtr powered = PowerEstimate::apply(flat, rider, surfaces);
        const double asphalt = at(powered, ChannelId::Power, 50.0);
        const double gravel = at(powered, ChannelId::Power, 150.0);
        // twice the rolling resistance more: 2 * 85 * 9.80665 * 0.005 * 5
        QVERIFY2(std::fabs(gravel - asphalt - 41.7) < 3.0, qPrintable(QString("%1 %2").arg(asphalt).arg(gravel)));
        QCOMPARE(at(powered, ChannelId::Power, 250.0), at(PowerEstimate::apply(flat, rider), ChannelId::Power, 250.0));
        QCOMPARE(Surfaces::factorAt(surfaces, 1200.0), 1.0);
        // where two overlap, the one marked last
        QCOMPARE(Surfaces::factorAt({{0.0, 900.0, "a", 2.0}, {400.0, 600.0, "b", 1.5}}, 500.0), 1.5);
    }

    void recordedPowerStays()
    {
        auto session = ride(100.0, 1.0, [](double t) { return QPointF(10.0 * t, 0.0); });
        session->channelForWriting(ChannelId::Power, "W").append(0.0, 123.0);
        const TelemetrySessionPtr complete = DerivedChannels::complete(session);
        PowerEstimate::Rider rider;
        rider.enabled = true;
        // the estimate goes beside it
        const TelemetrySessionPtr both = PowerEstimate::apply(complete, rider);
        QCOMPARE(both->channel(ChannelId::Power)->count(), 1);
        QCOMPARE(at(both, ChannelId::Power, 0.0), 123.0);
        QVERIFY(at(both, ChannelId::PowerEstimated, 50.0) > 100.0);
        QVERIFY(!both->derivedChannels().contains(ChannelId::Power));
    }

    void tiresAndPositions()
    {
        QCOMPARE(PowerEstimate::tireKind("700x25c"), QString("road"));
        QCOMPARE(PowerEstimate::tireKind("700 x 40"), QString("gravel"));
        QCOMPARE(PowerEstimate::tireKind("26x1.95"), QString("mtb"));
        QCOMPARE(PowerEstimate::tireKind("29x2,25"), QString("mtb"));
        QCOMPARE(PowerEstimate::tireKind("40-622"), QString("gravel"));
        QCOMPARE(PowerEstimate::tireKind("25-622"), QString("road"));
        QCOMPARE(PowerEstimate::tireKind("nice ones"), QString());
        for (const QString &tires : PowerEstimate::tires())
            {
                QVERIFY(PowerEstimate::crrOf(tires) > 0.0);
            }
        // a bigger rider shows the wind a bigger front
        QVERIFY(PowerEstimate::cdaOf("hoods", 95.0, 190.0) > PowerEstimate::cdaOf("hoods", 60.0, 165.0));
        QCOMPARE(PowerEstimate::cdaOf("hoods", 75.0, 178.0), 0.36);
        PowerEstimate::Rider rider;
        rider.tires = "gravel-slow";
        QCOMPARE(PowerEstimate::crr(rider), 0.010);
        rider.tires = PowerEstimate::OwnValue;
        rider.crr = 0.0042;
        QCOMPARE(PowerEstimate::crr(rider), 0.0042);
    }

    void windAgainstAndBehind()
    {
        // 8 m/s north on level ground on a day with 5 m/s from the north 10 m up
        auto recorded = ride(300.0, 1.0, [](double t) { return QPointF(8.0 * t, 0.0); });
        recorded->setStartUtc(QDateTime(QDate(2025, 7, 15), QTime(6, 0), QTimeZone::utc()));
        const TelemetrySessionPtr north = DerivedChannels::complete(recorded);
        PowerEstimate::Rider rider;
        rider.enabled = true;
        Weather::Air air;
        air.windSpeed = 5.0;
        air.windFrom = 0.0;
        Weather weather;
        weather.firstHour = QDateTime(QDate(2025, 7, 15), QTime(0, 0), QTimeZone::utc()).toSecsSinceEpoch();
        weather.places.append({0.0, QVector<Weather::Air>(24, air)});
        const double calm = at(PowerEstimate::apply(north, rider), ChannelId::Power, 150.0);
        const double against = at(PowerEstimate::apply(WeatherChannels::add(north, weather, 60.0), rider), ChannelId::Power, 150.0);
        QVERIFY(std::fabs(at(WeatherChannels::add(north, weather, 60.0), ChannelId::Headwind, 150.0) - 3.0) < 0.05);
        weather.places[0].hours.fill([&] { air.windFrom = 180.0; return air; }());
        const double behind = at(PowerEstimate::apply(WeatherChannels::add(north, weather, 60.0), rider), ChannelId::Power, 150.0);
        weather.places[0].hours.fill([&] { air.windFrom = 90.0; return air; }());
        const double across = at(PowerEstimate::apply(WeatherChannels::add(north, weather, 60.0), rider), ChannelId::Power, 150.0);
        // from the east, to one riding north: from the right
        QVERIFY(std::fabs(at(WeatherChannels::add(north, weather, 60.0), ChannelId::WindRelative, 150.0) - 90.0) < 2.0);
        // the air met at 8 + 3 and 8 - 3 m/s instead of 8: drag as the square of it
        QVERIFY2(against > calm * 1.4, qPrintable(QString("%1 %2").arg(calm).arg(against)));
        QVERIFY2(behind < calm * 0.7, qPrintable(QString("%1 %2").arg(calm).arg(behind)));
        QVERIFY2(std::fabs(across - calm) < calm * 0.05, qPrintable(QString("%1 %2").arg(calm).arg(across)));
    }

    void gearsFromSpeedAndCadence()
    {
        // 90 rpm all along; 34x17 for the first minute, a shift to 34x15, then coasting downhill
        Drivetrain bike;
        bike.chainrings = {34, 50};
        bike.cassette = Gears::parseTeeth("11, 13, 15, 17, 19, 21, 24, 28, 32");
        bike.wheelMm = 2100.0;
        const auto metersPerSecond = [](double front, double rear) { return 90.0 / 60.0 * front / rear * 2.1; };
        auto session = std::make_shared<TelemetrySession>();
        Channel &speed = session->channelForWriting(ChannelId::Speed, "m/s");
        Channel &cadence = session->channelForWriting(ChannelId::Cadence, "rpm");
        for (int t = 0; t <= 180; ++t)
            {
                const bool coasting = t > 120;
                // a little noise, as a real ride has
                const double wobble = 1.0 + 0.02 * ((t % 3) - 1);
                speed.append(t, (t < 60 ? metersPerSecond(34, 17) : metersPerSecond(34, 15)) * wobble * (coasting ? 1.6 : 1.0));
                cadence.append(t, coasting ? 0.0 : 90.0);
            }
        const TelemetrySessionPtr geared = Gears::apply(session, bike);
        QCOMPARE(at(geared, ChannelId::RearGear, 30.0), 17.0);
        QCOMPARE(at(geared, ChannelId::FrontGear, 30.0), 34.0);
        QCOMPARE(at(geared, ChannelId::RearGear, 100.0), 15.0);
        // the largest sprocket is gear 1: 15 is the third smallest of nine
        QCOMPARE(at(geared, ChannelId::RearGearNumber, 100.0), 7.0);
        QVERIFY(std::fabs(at(geared, ChannelId::GearRatio, 100.0) - 34.0 / 15.0) < 1e-9);
        // coasting: the last gear stays
        QCOMPARE(at(geared, ChannelId::RearGear, 170.0), 15.0);
        // nothing without the bike's gears, and recorded gears are kept
        QCOMPARE(Gears::apply(session, Drivetrain()), TelemetrySessionPtr(session));
        // rings and sprockets typed into one field: no bike's, nothing worked out
        Drivetrain jumbled = bike;
        jumbled.cassette = Gears::parseTeeth("11 12 13 14 15 16 17 18 19 21 23 25 28 30 32 34 36");
        QCOMPARE(Gears::apply(session, jumbled), TelemetrySessionPtr(session));
    }

    void wheelsAndTeeth()
    {
        QCOMPARE(qRound(Gears::circumferenceOf("700x25c")), 2111);
        QCOMPARE(qRound(Gears::circumferenceOf("25-622")), 2111);
        QCOMPARE(qRound(Gears::circumferenceOf("29x2.25")), 2313);
        QCOMPARE(qRound(Gears::circumferenceOf("26 x 1.95")), 2067);
        QCOMPARE(qRound(Gears::circumferenceOf("27.5x2.2")), 2186);
        QCOMPARE(Gears::circumferenceOf("big ones"), 0.0);
        QCOMPARE(Gears::parseTeeth("50/34"), (QVector<int>{34, 50}));
        QCOMPARE(Gears::parseTeeth("11 13 15, 3, 200"), (QVector<int>{11, 13, 15}));
        Drivetrain none;
        QCOMPARE(none.circumferenceMm(), 2105.0);
    }

    void windByHand()
    {
        auto recorded = ride(300.0, 1.0, [](double t) { return QPointF(8.0 * t, 0.0); });
        const TelemetrySessionPtr north = DerivedChannels::complete(recorded);
        // 5 m/s from the north, to one riding north: all of what reaches the rider is against
        const TelemetrySessionPtr windy = WeatherChannels::addWind(north, {true, 5.0, 0.0}, 60.0);
        QVERIFY(std::fabs(at(windy, ChannelId::Headwind, 150.0) - 3.0) < 0.05);
        QCOMPARE(at(windy, ChannelId::WindSpeed, 150.0), 5.0);
        QVERIFY(!windy->channel(ChannelId::AirDensity));
        QCOMPARE(WeatherChannels::addWind(north, HandWind(), 60.0), north);
    }

    void weatherBetweenPlacesAndHours()
    {
        const QByteArray answer = R"({"hourly":{"time":["2025-07-15T00:00","2025-07-15T01:00"],
            "temperature_2m":[10.0,20.0],"surface_pressure":[1000.0,990.0],
            "wind_speed_10m":[2.0,4.0],"wind_direction_10m":[350,10]}})";
        const qint64 midnight = QDateTime(QDate(2025, 7, 15), QTime(0, 0), QTimeZone::utc()).toSecsSinceEpoch();
        const QVector<Weather::Air> hours = WeatherStore::parse(answer, midnight);
        QCOMPARE(hours.size(), 2);
        QCOMPARE(hours.at(1).windSpeed, 4.0);
        QVERIFY(!hours.at(0).seaLevel);
        QVERIFY(WeatherStore::parse("{\"error\":true}", midnight).isEmpty());
        // without a first hour: from the answer's own first, not from 1970
        QCOMPARE(WeatherStore::parse(answer, 0).size(), 2);
        // years of hours (times in milliseconds, garbage) are no answer about a ride
        const QByteArray years = R"({"days":[{"hours":[{"datetimeEpoch":1752541200,"temp":18.0,"windspeed":36.0,
            "winddir":90.0,"pressure":1013.0},{"datetimeEpoch":1752541200000,"temp":19.0,"windspeed":18.0,"winddir":95.0,
            "pressure":1012.0}]}]})";
        QVERIFY(WeatherStore::parse(years, midnight).isEmpty());
        // the other services: km/h, the pressure at the sea, times as seconds; hours before the first as the first
        const QByteArray crossing = R"({"days":[{"hours":[{"datetimeEpoch":1752541200,"temp":18.0,"windspeed":36.0,
            "winddir":90.0,"pressure":1013.0},{"datetimeEpoch":1752544800,"temp":19.0,"windspeed":18.0,"winddir":95.0,
            "pressure":1012.0}]}]})";
        const QVector<Weather::Air> crossed = WeatherStore::parse(crossing, midnight);
        // its first hour is 01:00: midnight takes it too
        QCOMPARE(crossed.size(), 3);
        QVERIFY(std::fabs(crossed.at(0).windSpeed - 10.0) < 1e-9);
        QVERIFY(std::fabs(crossed.at(2).windSpeed - 5.0) < 1e-9);
        QVERIFY(crossed.at(0).seaLevel);
        const QByteArray weatherApi = R"({"forecast":{"forecastday":[{"hour":[{"time_epoch":1752548400,"temp_c":21.0,
            "wind_kph":7.2,"wind_degree":180,"pressure_mb":1010.0}]}]}})";
        const QVector<Weather::Air> api = WeatherStore::parse(weatherApi, midnight);
        QCOMPARE(api.size(), 4);   // midnight to 3 o'clock, all as the one reading
        QVERIFY(std::fabs(api.at(3).windSpeed - 2.0) < 1e-9);
        // at the sea 1013 hPa; 1000 m up, about 12 % less dense
        Weather::Air sea;
        sea.seaLevel = true;
        QVERIFY(std::fabs(sea.density(1000.0) / sea.density(0.0) - std::exp(-1000.0 / 8434.5)) < 1e-9);
        Weather weather;
        weather.firstHour = 1000000;
        weather.places.append({0.0, hours});
        const Weather::Air half = weather.at(0.0, 1000000 + 1800);
        QVERIFY(std::fabs(half.celsius - 15.0) < 1e-9);
        // 350 and 10 degrees meet at north
        QVERIFY2(half.windFrom < 5.0 || half.windFrom > 355.0, qPrintable(QString::number(half.windFrom)));
        // a second place 10 km on with still air: half the wind half way
        weather.places.append({10000.0, QVector<Weather::Air>(2)});
        QVERIFY(std::fabs(weather.at(5000.0, 1000000).windSpeed - 1.0) < 1e-9);
        QVERIFY(std::fabs(Weather::Air().density() - 1.225) < 0.005);
        // nothing is fetched or found for a ride without a date
        WeatherStore::instance()->setFolder(QDir::tempPath() + "/rtv-no-weather");
        bool waiting = true;
        QVERIFY(WeatherStore::instance()->along(*ride(100.0, 1.0, [](double t) { return QPointF(8.0 * t, 0.0); }), WeatherChoice(),
                                                &waiting).isEmpty());
        QVERIFY(!waiting);
    }
};

QTEST_MAIN(TestDerived)
#include "test_derived.moc"
