import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  Grid,
  MenuItem,
  Paper,
  Slider,
  TextField,
  Typography,
} from '@mui/material';
import L from 'leaflet';
import {
  CircleMarker,
  MapContainer,
  Polygon,
  Polyline,
  Popup,
  Rectangle,
  Tooltip as LeafletTooltip,
  useMapEvents,
} from 'react-leaflet';

const ZONE_TYPES = [
  'general', 'entry_gate', 'exit_gate', 'walkway', 'stage_front', 'emergency_route', 'restricted',
];

function PolygonPicker({ activeIdx, onPick }) {
  useMapEvents({
    click(e) {
      if (activeIdx !== null && activeIdx !== undefined) onPick(activeIdx, e.latlng);
    },
  });
  return null;
}

function polygonToLatLngs(polygon) {
  return (polygon || []).map(([x, y]) => [(1 - Number(y)) * 100, Number(x) * 100]);
}
import { api, apiErrorMessage } from '../api/client';
import StatusChip from '../components/StatusChip';
import { RISK_COLORS } from '../theme';

// Map normalized [0..1] camera frame coords into Leaflet CRS.Simple [y, x] bounds [0..100]
function zoneToBounds(z) {
  const yTop = (1 - z.y1) * 100;
  const yBot = (1 - z.y2) * 100;
  const xLeft = z.x1 * 100;
  const xRight = z.x2 * 100;
  return [
    [yBot, xLeft],
    [yTop, xRight],
  ];
}

export default function VenueMapPage({ user, telemetrySnap }) {
  const canEdit = Boolean(user?.permissions?.configure_settings);
  const [zones, setZones] = useState([]);
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const [polygonModeIdx, setPolygonModeIdx] = useState(null);

  useEffect(() => {
    api.get('/zones').then(({ data }) => setZones(data || [])).catch(() => {});
  }, []);

  const zoneStats = telemetrySnap?.telemetry?.zone_stats || {};

  const updateZoneField = (idx, key, val) => {
    setZones((prev) => prev.map((z, i) => (i === idx ? { ...z, [key]: val } : z)));
  };

  const handleMapPick = (idx, latlng) => {
    const x = Math.min(1, Math.max(0, Number(latlng.lng) / 100));
    const y = Math.min(1, Math.max(0, 1 - Number(latlng.lat) / 100));
    setZones((prev) =>
      prev.map((z, i) => {
        if (i !== idx) return z;
        const polygon = [...(z.polygon || []), [Number(x.toFixed(4)), Number(y.toFixed(4))]];
        const xs = polygon.map((p) => p[0]);
        const ys = polygon.map((p) => p[1]);
        return {
          ...z,
          polygon,
          x1: Math.min(...xs),
          x2: Math.max(...xs),
          y1: Math.min(...ys),
          y2: Math.max(...ys),
        };
      })
    );
  };

  const handleSave = async () => {
    setError('');
    setStatusMsg('');
    try {
      const payload = zones.map((z) => ({
        ...z,
        x1: Math.min(Number(z.x1), Number(z.x2) - 0.02),
        x2: Math.max(Number(z.x2), Number(z.x1) + 0.02),
        y1: Math.min(Number(z.y1), Number(z.y2) - 0.02),
        y2: Math.max(Number(z.y2), Number(z.y1) + 0.02),
        area_sqm: z.area_sqm ? Number(z.area_sqm) : 0,
        zone_type: z.zone_type || 'general',
        polygon: z.polygon && z.polygon.length >= 3 ? z.polygon : null,
        expected_direction_deg:
          z.expected_direction_deg === '' || z.expected_direction_deg == null
            ? null
            : Number(z.expected_direction_deg),
        max_people: z.max_people ? Number(z.max_people) : null,
      }));
      const { data } = await api.put('/zones', payload);
      setZones(data);
      setStatusMsg('Zones saved and applied to live AI inference.');
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to save zones.'));
    }
  };

  // Sample festival stage / evacuation corridor guides on CRS.Simple [0..100]
  const evacCorridor = [
    [15, 34],
    [25, 50],
    [55, 50],
    [80, 18],
  ];

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        Interactive Venue Map & Zone Configuration (Leaflet)
      </Typography>

      {statusMsg && <Alert severity="success" sx={{ mb: 2 }}>{statusMsg}</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Grid container spacing={2}>
        <Grid item xs={12} lg={7}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="subtitle1" fontWeight={600} gutterBottom>
              Live Festival Grounds Density & Evacuation Map
            </Typography>
            <Box sx={{ height: 470, borderRadius: 1.5, overflow: 'hidden', bgcolor: '#F8FAFC', border: '1px solid #E2E8F0' }}>
              <MapContainer
                crs={L.CRS.Simple}
                bounds={[[0, 0], [100, 100]]}
                center={[50, 50]}
                zoom={2}
                minZoom={1}
                maxZoom={4}
                style={{ height: '100%', width: '100%', background: '#EFF6FF' }}
              >
                <PolygonPicker activeIdx={polygonModeIdx} onPick={handleMapPick} />
                {/* Stage structure marker */}
                <Polygon
                  positions={[
                    [88, 72],
                    [96, 72],
                    [96, 96],
                    [88, 96],
                  ]}
                  pathOptions={{ color: '#A855F7', fillOpacity: 0.35 }}
                >
                  <LeafletTooltip permanent direction="center">
                    Main Stage
                  </LeafletTooltip>
                </Polygon>

                {/* Evacuation Route */}
                <Polyline
                  positions={evacCorridor}
                  pathOptions={{ color: '#22C55E', dashArray: '6 6', weight: 3 }}
                >
                  <LeafletTooltip sticky>Marked Evacuation Corridor</LeafletTooltip>
                </Polyline>

                {/* Camera Node */}
                <CircleMarker center={[94, 8]} radius={8} pathOptions={{ color: '#38BDF8', fillOpacity: 0.9 }}>
                  <Popup>
                    <b>{telemetrySnap?.source_label || 'Main Festival Cam 01'}</b>
                    <br />
                    Status: {telemetrySnap?.status || 'Offline'}
                  </Popup>
                </CircleMarker>

                {/* Configured Zones */}
                {zones
                  .filter((z) => z.enabled)
                  .map((z) => {
                    const stat = zoneStats[z.name];
                    const level = stat?.density_level || 'Low';
                    const color = RISK_COLORS[level] || z.color || '#3B82F6';
                    if (z.polygon && z.polygon.length >= 3) {
                      return (
                        <Polygon
                          key={z.name}
                          positions={polygonToLatLngs(z.polygon)}
                          pathOptions={{
                            color,
                            weight: z.is_pathway ? 3 : 2,
                            dashArray: z.is_pathway ? '5 4' : undefined,
                            fillOpacity: 0.28,
                          }}
                        >
                          <Popup>
                            <b>{z.name}</b> (polygon zone, {z.zone_type || 'general'})
                            <br />
                            People: {stat?.count ?? 0}
                            <br />
                            Level: {level}
                          </Popup>
                          <LeafletTooltip direction="center" permanent>
                            {z.name}: {stat?.count ?? 0}
                          </LeafletTooltip>
                        </Polygon>
                      );
                    }
                    return (
                      <Rectangle
                        key={z.name}
                        bounds={zoneToBounds(z)}
                        pathOptions={{
                          color,
                          weight: z.is_pathway ? 3 : 2,
                          dashArray: z.is_pathway ? '5 4' : undefined,
                          fillOpacity: 0.28,
                        }}
                      >
                        <Popup>
                          <b>{z.name}</b> ({z.is_pathway ? 'Pathway / Exit' : 'Crowd Zone'})
                          <br />
                          People: {stat?.count ?? 0}
                          <br />
                          Est. Density:{' '}
                          {stat?.estimated_density != null
                            ? `${stat.estimated_density.toFixed(2)} ppl/m²`
                            : 'Area N/A'}
                          <br />
                          Level: {level}
                        </Popup>
                        <LeafletTooltip direction="center" permanent>
                          {z.name}: {stat?.count ?? 0}
                        </LeafletTooltip>
                      </Rectangle>
                    );
                  })}
              </MapContainer>
            </Box>
          </Paper>
        </Grid>

        <Grid item xs={12} lg={5}>
          <Paper sx={{ p: 2, maxHeight: 545, overflowY: 'auto' }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5 }}>
              <Typography variant="subtitle1" fontWeight={600}>
                Zone ROI & Area Thresholds
              </Typography>
              {canEdit && (
                <Button variant="contained" size="small" onClick={handleSave}>
                  Save Zones
                </Button>
              )}
            </Box>

            {zones.map((z, idx) => {
              const stat = zoneStats[z.name];
              return (
                <Paper key={idx} variant="outlined" sx={{ p: 1.5, mb: 1.5, bgcolor: '#F8FAFC' }}>
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                    <TextField
                      size="small"
                      label="Zone Name"
                      value={z.name}
                      disabled={!canEdit}
                      onChange={(e) => updateZoneField(idx, 'name', e.target.value)}
                    />
                    {stat && <StatusChip label={stat.density_level} />}
                  </Box>

                  <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                    <FormControlLabel
                      control={
                        <Checkbox
                          size="small"
                          checked={Boolean(z.enabled)}
                          disabled={!canEdit}
                          onChange={(e) => updateZoneField(idx, 'enabled', e.target.checked)}
                        />
                      }
                      label="Enabled"
                    />
                    <FormControlLabel
                      control={
                        <Checkbox
                          size="small"
                          checked={Boolean(z.is_pathway)}
                          disabled={!canEdit}
                          onChange={(e) => updateZoneField(idx, 'is_pathway', e.target.checked)}
                        />
                      }
                      label="Pathway / Exit"
                    />
                    <TextField
                      size="small"
                      type="number"
                      label="Area (m²)"
                      sx={{ width: 110 }}
                      value={z.area_sqm ?? 0}
                      disabled={!canEdit}
                      onChange={(e) => updateZoneField(idx, 'area_sqm', Number(e.target.value))}
                    />
                  </Box>

                  <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                    <TextField
                      select
                      size="small"
                      label="Zone Type"
                      sx={{ width: 170 }}
                      value={z.zone_type || 'general'}
                      disabled={!canEdit}
                      onChange={(e) => updateZoneField(idx, 'zone_type', e.target.value)}
                    >
                      {ZONE_TYPES.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}
                    </TextField>
                    <TextField
                      size="small"
                      type="number"
                      label="Expected Dir° (0=E,90=S)"
                      sx={{ width: 170 }}
                      value={z.expected_direction_deg ?? ''}
                      disabled={!canEdit}
                      onChange={(e) => updateZoneField(idx, 'expected_direction_deg', e.target.value === '' ? null : Number(e.target.value))}
                    />
                    <TextField
                      size="small"
                      type="number"
                      label="Max People (optional)"
                      sx={{ width: 150 }}
                      value={z.max_people ?? ''}
                      disabled={!canEdit}
                      onChange={(e) => updateZoneField(idx, 'max_people', e.target.value === '' ? null : Number(e.target.value))}
                    />
                  </Box>

                  {canEdit && (
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                      <Button
                        size="small"
                        variant={polygonModeIdx === idx ? 'contained' : 'outlined'}
                        onClick={() => setPolygonModeIdx(polygonModeIdx === idx ? null : idx)}
                      >
                        {polygonModeIdx === idx ? 'Click map to add points…' : 'Draw Polygon'}
                      </Button>
                      <Button
                        size="small"
                        variant="outlined"
                        color="warning"
                        disabled={!(z.polygon && z.polygon.length > 0)}
                        onClick={() => updateZoneField(idx, 'polygon', null)}
                      >
                        Clear Polygon
                      </Button>
                      <Typography variant="caption" color="text.secondary">
                        {z.polygon && z.polygon.length >= 3
                          ? `Polygon active (${z.polygon.length} pts) — membership uses polygon`
                          : z.polygon && z.polygon.length > 0
                            ? `Polygon draft (${z.polygon.length} pts, need ≥3)`
                            : 'Rectangle zone (sliders below)'}
                      </Typography>
                    </Box>
                  )}

                  <Grid container spacing={1} sx={{ mt: 0.5 }}>
                    {[
                      ['x1', 'Left (X1)'],
                      ['x2', 'Right (X2)'],
                      ['y1', 'Top (Y1)'],
                      ['y2', 'Bottom (Y2)'],
                    ].map(([coord, label]) => (
                      <Grid item xs={6} key={coord}>
                        <Typography variant="caption" color="text.secondary">
                          {label}: {Number(z[coord]).toFixed(2)}
                        </Typography>
                        <Slider
                          size="small"
                          min={0}
                          max={1}
                          step={0.01}
                          disabled={!canEdit}
                          value={Number(z[coord])}
                          onChange={(_, v) => updateZoneField(idx, coord, v)}
                        />
                      </Grid>
                    ))}
                  </Grid>
                </Paper>
              );
            })}
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
