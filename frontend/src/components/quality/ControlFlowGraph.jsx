import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Maximize2, Minimize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import Button from '../ui/Button';

/**
 * Determine whether a directed CFG edge connects consecutive nodes on the active path.
 */
function isEdgeOnActivePath(edge, activeNodes) {
  if (!activeNodes || activeNodes.length < 2) return false;
  for (let i = 0; i < activeNodes.length - 1; i += 1) {
    if (activeNodes[i] === edge.from && activeNodes[i + 1] === edge.to) {
      return true;
    }
  }
  return false;
}

function scaleX(x) {
  return Math.round(x * 1.24 + 42);
}

function scaleY(y) {
  return Math.round(y * 1.12 + 24);
}

function buildEdgePath(fromPos, toPos, edge) {
  const x1 = fromPos.x;
  const y1 = fromPos.y;
  const x2 = toPos.x;
  const y2 = toPos.y;

  // Loop-back edges along the mandatory-skills cycle on the left column
  if (edge.from === 'N13T' && edge.to === 'N12') {
    return `M ${x1 + 106} ${y1} Q ${x1 + 245} ${y1 + 6} ${x2 - 36} ${y2 - 26}`;
  }
  if (edge.from === 'N13F' && edge.to === 'N12') {
    return `M ${x1 + 106} ${y1} Q ${x1 + 245} ${y1 - 6} ${x2 - 36} ${y2 + 26}`;
  }
  if (edge.to === 'END') {
    const midY = Math.max(y1 + 48, y2 - 48);
    return `M ${x1} ${y1 + 22} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2 - 22}`;
  }
  if (Math.abs(x1 - x2) < 10 && Math.abs(y2 - y1) > 105) {
    const bend = x1 + 64;
    return `M ${x1} ${y1 + 25} Q ${bend} ${(y1 + y2) / 2} ${x2} ${y2 - 25}`;
  }
  if (Math.abs(y1 - y2) < 12) {
    const dir = x2 > x1 ? 1 : -1;
    return `M ${x1 + dir * 108} ${y1} L ${x2 - dir * 106} ${y2}`;
  }

  return `M ${x1} ${y1 + 25} L ${x2} ${y2 - 25}`;
}

/**
 * Interactive SVG Control Flow Graph with automatic Fit-to-View initialization,
 * zoom controls, mouse-drag panning, fullscreen mode, and execution path highlighting.
 */
export default function ControlFlowGraph({ cfg, activePath, onClearPath }) {
  const [fitMode, setFitMode] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [fullscreen, setFullscreen] = useState(false);

  const inlineCanvasRef = useRef(null);
  const modalCanvasRef = useRef(null);
  const dragRef = useRef({ active: false, startX: 0, startY: 0, scrollLeft: 0, scrollTop: 0 });
  const [isDragging, setIsDragging] = useState(false);

  const activeNodes = activePath?.nodes || null;
  const activeNodeSet = useMemo(() => new Set(activeNodes || []), [activeNodes]);

  const posById = useMemo(() => {
    const map = {};
    (cfg?.nodes || []).forEach((n) => {
      map[n.id] = { x: scaleX(n.x), y: scaleY(n.y), node: n };
    });
    return map;
  }, [cfg]);

  useEffect(() => {
    if (!fullscreen) return undefined;
    const handleEsc = (e) => {
      if (e.key === 'Escape') setFullscreen(false);
    };
    document.addEventListener('keydown', handleEsc);
    return () => document.removeEventListener('keydown', handleEsc);
  }, [fullscreen]);

  if (!cfg?.nodes?.length) return null;

  const handleZoomOut = () => {
    setFitMode(false);
    setZoom((z) => Math.max(0.6, Number((z - 0.15).toFixed(2))));
  };

  const handleZoomIn = () => {
    setFitMode(false);
    setZoom((z) => Math.min(1.85, Number((z + 0.15).toFixed(2))));
  };

  const handleFit = () => {
    setFitMode(true);
    setZoom(1);
  };

  const handleReset = () => {
    setFitMode(true);
    setZoom(1);
    onClearPath?.();
  };

  const startPan = (e, refObj) => {
    const el = refObj.current;
    if (!el || fitMode) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      scrollLeft: el.scrollLeft,
      scrollTop: el.scrollTop,
    };
    setIsDragging(true);
  };

  const movePan = (e, refObj) => {
    if (!dragRef.current.active) return;
    const el = refObj.current;
    if (!el) return;
    el.scrollLeft = dragRef.current.scrollLeft - (e.clientX - dragRef.current.startX);
    el.scrollTop = dragRef.current.scrollTop - (e.clientY - dragRef.current.startY);
  };

  const stopPan = () => {
    dragRef.current.active = false;
    setIsDragging(false);
  };

  const renderGraphSurface = (isExpanded = false) => {
    const containerRef = isExpanded ? modalCanvasRef : inlineCanvasRef;
    const svgStyle = fitMode
      ? {
          width: '100%',
          height: isExpanded ? 'calc(100vh - 140px)' : '560px',
          display: 'block',
          margin: '0 auto',
        }
      : {
          width: `${Math.round(zoom * 1160)}px`,
          height: 'auto',
          display: 'block',
          margin: '0 auto',
        };

    return (
      <div className="cfg-viewer-shell">
        <div className="cfg-toolbar">
          <div className="cfg-legend">
            <span className="cfg-legend-item">
              <i className="cfg-swatch is-boundary" /> Start / End
            </span>
            <span className="cfg-legend-item">
              <i className="cfg-swatch is-decision" /> Decision
            </span>
            <span className="cfg-legend-item">
              <i className="cfg-swatch is-terminal" /> Screening Outcome
            </span>
            {activePath && (
              <span className="version-pill">Selected: {activePath.path_id}</span>
            )}
          </div>

          <div className="cfg-controls">
            <Button
              variant="secondary"
              size="sm"
              aria-label="Zoom out control flow graph"
              disabled={!fitMode && zoom <= 0.6}
              onClick={handleZoomOut}
            >
              <ZoomOut size={13} aria-hidden="true" />
            </Button>
            <span className="cfg-zoom-readout">
              {fitMode ? 'Fit' : `${Math.round(zoom * 100)}%`}
            </span>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Zoom in control flow graph"
              disabled={!fitMode && zoom >= 1.85}
              onClick={handleZoomIn}
            >
              <ZoomIn size={13} aria-hidden="true" />
            </Button>
            <Button variant={fitMode ? 'primary' : 'secondary'} size="sm" onClick={handleFit}>
              Fit
            </Button>
            <Button variant="secondary" size="sm" onClick={handleReset}>
              <RotateCcw size={13} aria-hidden="true" />
              Reset
            </Button>
            <Button
              variant="secondary"
              size="sm"
              aria-label={isExpanded ? 'Exit fullscreen control flow graph' : 'Expand control flow graph fullscreen'}
              onClick={() => setFullscreen((prev) => !prev)}
            >
              {isExpanded ? <Minimize2 size={13} aria-hidden="true" /> : <Maximize2 size={13} aria-hidden="true" />}
              {isExpanded ? 'Close' : 'Expand'}
            </Button>
          </div>
        </div>

        <div
          ref={containerRef}
          className={`cfg-canvas-wrap${isExpanded ? ' is-fullscreen' : ''}`}
          role="region"
          aria-label="Control Flow Graph for evaluate_application"
          style={{
            cursor: !fitMode ? (isDragging ? 'grabbing' : 'grab') : 'default',
            userSelect: isDragging ? 'none' : 'auto',
          }}
          onMouseDown={(e) => startPan(e, containerRef)}
          onMouseMove={(e) => movePan(e, containerRef)}
          onMouseUp={stopPan}
          onMouseLeave={stopPan}
        >
          <svg
            viewBox="0 0 1240 1120"
            preserveAspectRatio="xMidYMid meet"
            style={svgStyle}
          >
            <defs>
              <marker
                id={`cfg-arrow-${isExpanded ? 'fs' : 'main'}`}
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#8f897f" />
              </marker>
              <marker
                id={`cfg-arrow-active-${isExpanded ? 'fs' : 'main'}`}
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#151515" />
              </marker>
            </defs>

            {(cfg.edges || []).map((edge) => {
              const fromPos = posById[edge.from];
              const toPos = posById[edge.to];
              if (!fromPos || !toPos) return null;

              const active = isEdgeOnActivePath(edge, activeNodes);
              const dimmed = Boolean(activeNodes && !active);
              const pathD = buildEdgePath(fromPos, toPos, edge);

              const isVert = Math.abs(fromPos.x - toPos.x) < 10;
              const labelX = (fromPos.x + toPos.x) / 2 + (isVert ? 20 : 0);
              const labelY = (fromPos.y + toPos.y) / 2 - (isVert ? 0 : 8);

              return (
                <g key={edge.id} style={{ opacity: dimmed ? 0.36 : 1, transition: 'opacity 0.16s ease' }}>
                  <path
                    d={pathD}
                    fill="none"
                    stroke={active ? '#151515' : '#9b958b'}
                    strokeWidth={active ? 2.7 : 1.5}
                    markerEnd={
                      active
                        ? `url(#cfg-arrow-active-${isExpanded ? 'fs' : 'main'})`
                        : `url(#cfg-arrow-${isExpanded ? 'fs' : 'main'})`
                    }
                  />
                  {edge.label && (
                    <g transform={`translate(${labelX}, ${labelY})`}>
                      <rect
                        x="-22"
                        y="-10"
                        width="44"
                        height="19"
                        rx="5"
                        fill="#fdfcf9"
                        stroke={active ? '#151515' : '#cfc9bf'}
                        strokeWidth={active ? '1.3' : '1'}
                      />
                      <text
                        textAnchor="middle"
                        dominantBaseline="central"
                        fontSize="10.5"
                        fontWeight="650"
                        fill={active ? '#151515' : '#4a4742'}
                      >
                        {edge.label}
                      </text>
                    </g>
                  )}
                </g>
              );
            })}

            {(cfg.nodes || []).map((node) => {
              const pos = posById[node.id];
              const active = activeNodeSet.has(node.id);
              const dimmed = Boolean(activeNodes && !active);
              const isDecision = node.kind === 'decision';
              const isBoundary = node.kind === 'start' || node.kind === 'end';
              const isTerminal = node.kind === 'terminal';

              const fill = active
                ? '#151515'
                : isBoundary
                ? '#151515'
                : isTerminal
                ? '#efece5'
                : '#fdfcf9';
              const stroke = active || isBoundary ? '#151515' : '#4a4742';
              const textColor = active || isBoundary ? '#ffffff' : '#151515';

              return (
                <g
                  key={node.id}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  style={{ opacity: dimmed ? 0.44 : 1, transition: 'opacity 0.16s ease' }}
                >
                  {isDecision ? (
                    <polygon
                      points="0,-28 118,0 0,28 -118,0"
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={active ? 2.4 : 1.5}
                    />
                  ) : (
                    <rect
                      x={isTerminal ? -128 : -114}
                      y="-22"
                      width={isTerminal ? 256 : 228}
                      height="44"
                      rx={isBoundary ? 22 : 9}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={active ? 2.4 : isTerminal ? 1.8 : 1.4}
                    />
                  )}

                  <text
                    y="-5"
                    textAnchor="middle"
                    fontSize="10.5"
                    fontWeight="750"
                    fill={textColor}
                    style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace' }}
                  >
                    {node.id} {node.line ? `· L${node.line}` : ''}
                  </text>
                  <text
                    y="11"
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight="600"
                    fill={textColor}
                  >
                    {node.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      </div>
    );
  };

  return (
    <>
      {renderGraphSurface(false)}

      {fullscreen &&
        createPortal(
          <div
            className="cfg-fullscreen-backdrop"
            role="dialog"
            aria-modal="true"
            aria-label="Expanded Control Flow Graph viewer"
          >
            <div className="cfg-fullscreen-panel">{renderGraphSurface(true)}</div>
          </div>,
          document.body
        )}
    </>
  );
}
