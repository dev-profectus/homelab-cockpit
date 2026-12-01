interface SparklineProps {
  values: number[];
  strokeColor: string;
  label: string;
}

export function Sparkline({ values, strokeColor, label }: SparklineProps) {
  const safe = values.length === 0 ? [0, 0] : values.length === 1 ? [values[0], values[0]] : values;
  const min = Math.min(...safe);
  const max = Math.max(...safe);
  const span = Math.max(max - min, 1);
  const width = 180;
  const height = 34;

  const coords = safe.map((v, idx) => {
    const x = (idx / (safe.length - 1)) * width;
    const y = height - 4 - ((v - min) / span) * (height - 8);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const linePoints = coords.join(" ");
  const areaPoints = `0,${height} ${linePoints} ${width},${height}`;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="mt-2.5 h-8 w-full overflow-visible"
      role="img"
      aria-label={label}
      data-testid="sparkline"
    >
      <polygon points={areaPoints} fill={strokeColor} fillOpacity="0.14" />
      <polyline
        fill="none"
        stroke={strokeColor}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={linePoints}
      />
    </svg>
  );
}
