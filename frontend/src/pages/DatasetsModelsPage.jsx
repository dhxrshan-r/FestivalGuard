import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Paper,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tabs,
  Typography,
} from '@mui/material';
import { api, apiErrorMessage } from '../api/client';

export default function DatasetsModelsPage({ initialTab = 0 }) {
  const [tab, setTab] = useState(initialTab);
  const [datasets, setDatasets] = useState([]);
  const [models, setModels] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => { setTab(initialTab); }, [initialTab]);

  const load = async () => {
    setError('');
    try {
      const [{ data: ds }, { data: md }] = await Promise.all([
        api.get('/datasets'),
        api.get('/models'),
      ]);
      setDatasets(ds || []);
      setModels(md || []);
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to load registry data.'));
    }
  };

  useEffect(() => { load(); }, []);

  return (
    <Box>
      <Typography variant="h5" gutterBottom>Datasets &amp; Model Registry</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Values are read live from disk (`datasets/`, `models/`, `sample_videos/`).
        No accuracy is shown here — measured results live in `docs/model_evaluation.md`.
      </Typography>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <Box
        sx={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 1,
          mb: 2,
          borderBottom: '1px solid #E2E8F0',
        }}
      >
        <Tabs value={tab} onChange={(_, v) => setTab(v)}>
          <Tab label={`Datasets (${datasets.length})`} />
          <Tab label={`Models (${models.length})`} />
        </Tabs>
        <Button size="small" variant="outlined" onClick={load} sx={{ mb: 0.5 }}>
          Refresh Registry
        </Button>
      </Box>

      {tab === 0 && (
        <Paper sx={{ p: 2 }}>
          {datasets.length === 0 ? (
            <Typography color="text.secondary">No datasets found on disk.</Typography>
          ) : (
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Dataset</TableCell><TableCell>Task</TableCell>
                  <TableCell align="right">Images</TableCell><TableCell align="right">Videos</TableCell>
                  <TableCell align="right">Annotations</TableCell><TableCell>Splits</TableCell>
                  <TableCell align="right">Size (MB)</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {datasets.map((d) => (
                  <TableRow key={d.name}>
                    <TableCell>{d.name}<Typography variant="caption" color="text.secondary" display="block">{d.path}</Typography></TableCell>
                    <TableCell>{d.task}</TableCell>
                    <TableCell align="right">{d.image_count}</TableCell>
                    <TableCell align="right">{d.video_count}</TableCell>
                    <TableCell align="right">{d.annotation_count}</TableCell>
                    <TableCell>
                      {[d.has_train_split && 'train', d.has_val_split && 'val'].filter(Boolean).join(', ') || '—'}
                    </TableCell>
                    <TableCell align="right">{d.size_mb ?? '—'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Paper>
      )}

      {tab === 1 && (
        <Paper sx={{ p: 2 }}>
          {models.length === 0 ? (
            <Typography color="text.secondary">No model weights found in models/.</Typography>
          ) : (
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Model File</TableCell><TableCell>Task</TableCell>
                  <TableCell align="right">Size (MB)</TableCell><TableCell>Loaded</TableCell><TableCell>Device</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {models.map((m) => (
                  <TableRow key={m.name}>
                    <TableCell>{m.name}</TableCell>
                    <TableCell>{m.task}</TableCell>
                    <TableCell align="right">{m.size_mb}</TableCell>
                    <TableCell>{m.loaded ? 'Yes' : 'No'}</TableCell>
                    <TableCell>{m.device || '—'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Paper>
      )}
    </Box>
  );
}
