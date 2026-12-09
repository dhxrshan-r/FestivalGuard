import React from 'react';
import { Chip } from '@mui/material';
import { RISK_COLORS, STATUS_COLORS } from '../theme';

export default function StatusChip({ label, size = 'small' }) {
  const color = RISK_COLORS[label] || STATUS_COLORS[label] || '#3B82F6';
  return (
    <Chip
      label={label}
      size={size}
      sx={{
        bgcolor: `${color}22`,
        color,
        border: `1px solid ${color}66`,
        fontWeight: 600,
      }}
    />
  );
}
