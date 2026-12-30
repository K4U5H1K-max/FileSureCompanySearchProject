import { useState } from 'react';
import type { CompanyResultItem } from '../types/api';

interface IndiaLowPolyMapProps {
  company: CompanyResultItem;
  darkMode: boolean;
  onClose: () => void;
  onSearchByCin: (cin: string) => void;
}

/**
 * Coordinates mapped to the stylized low-poly India SVG viewBox (0 0 400 440).
 * Covers all canonical state/UT names returned by the FileSure backend.
 */
const STATE_COORDS: Record<string, { x: number; y: number }> = {
  'Ladakh': { x: 158, y: 46 },
  'Jammu and Kashmir': { x: 126, y: 66 },
  'Himachal Pradesh': { x: 146, y: 92 },
  'Punjab': { x: 120, y: 108 },
  'Chandigarh': { x: 136, y: 112 },
  'Uttarakhand': { x: 168, y: 112 },
  'Haryana': { x: 136, y: 134 },
  'Delhi': { x: 146, y: 144 },
  'Rajasthan': { x: 96, y: 168 },
  'Uttar Pradesh': { x: 186, y: 162 },
  'Bihar': { x: 248, y: 174 },
  'Sikkim': { x: 274, y: 144 },
  'Arunachal Pradesh': { x: 344, y: 130 },
  'Assam': { x: 318, y: 162 },
  'Nagaland': { x: 350, y: 162 },
  'Manipur': { x: 344, y: 184 },
  'Mizoram': { x: 332, y: 206 },
  'Tripura': { x: 314, y: 198 },
  'Meghalaya': { x: 300, y: 176 },
  'West Bengal': { x: 266, y: 202 },
  'Jharkhand': { x: 238, y: 202 },
  'Madhya Pradesh': { x: 152, y: 212 },
  'Gujarat': { x: 66, y: 222 },
  'Daman and Diu': { x: 84, y: 244 },
  'Dadra and Nagar Haveli': { x: 92, y: 248 },
  'Chhattisgarh': { x: 206, y: 232 },
  'Odisha': { x: 238, y: 242 },
  'Maharashtra': { x: 124, y: 268 },
  'Telangana': { x: 172, y: 284 },
  'Goa': { x: 108, y: 312 },
  'Andhra Pradesh': { x: 186, y: 316 },
  'Karnataka': { x: 134, y: 330 },
  'Tamil Nadu': { x: 168, y: 374 },
  'Puducherry': { x: 186, y: 368 },
  'Kerala': { x: 132, y: 382 },
  'Lakshadweep': { x: 90, y: 386 },
  'Andaman and Nicobar Islands': { x: 308, y: 370 },
};

interface Facet {
  points: string;
  warm?: boolean;
  shade: number;
}

/**
 * Stylized low-poly triangulated silhouette of India.
 * Facets use translucent non-zero black & subtle orange fills over ivory.
 */
const INDIA_FACETS: Facet[] = [
  // North (J&K, Ladakh, HP, Punjab, Uttarakhand)
  { points: '148,22 178,44 132,58', shade: 0.7 },
  { points: '148,22 132,58 106,52', shade: 0.4 },
  { points: '178,44 188,76 132,58', shade: 0.5, warm: true },
  { points: '106,52 132,58 118,90', shade: 0.6 },
  { points: '132,58 164,86 118,90', shade: 0.35 },
  { points: '132,58 188,76 164,86', shade: 0.55 },
  { points: '164,86 184,114 146,118', shade: 0.45 },
  { points: '118,90 164,86 146,118', shade: 0.65 },
  { points: '118,90 146,118 106,126', shade: 0.4 },

  // Rajasthan & Haryana / Delhi
  { points: '106,126 146,118 138,154', shade: 0.55 },
  { points: '106,126 138,154 72,158', shade: 0.3, warm: true },
  { points: '72,158 138,154 116,196', shade: 0.5 },
  { points: '72,158 116,196 58,194', shade: 0.65 },
  { points: '146,118 184,114 176,154', shade: 0.42 },
  { points: '146,118 176,154 138,154', shade: 0.58 },

  // UP, Bihar, Jharkhand, WB
  { points: '184,114 224,142 176,154', shade: 0.36 },
  { points: '176,154 224,142 214,182', shade: 0.62 },
  { points: '176,154 214,182 162,188', shade: 0.48 },
  { points: '138,154 176,154 162,188', shade: 0.32 },
  { points: '224,142 268,154 214,182', shade: 0.52 },
  { points: '268,154 282,190 250,214', shade: 0.46, warm: true },
  { points: '214,182 268,154 250,214', shade: 0.68 },
  { points: '214,182 250,214 212,216', shade: 0.4 },

  // Northeast
  { points: '268,154 284,136 292,158', shade: 0.5 },
  { points: '292,158 334,118 356,144', shade: 0.62 },
  { points: '292,158 356,144 334,174', shade: 0.38 },
  { points: '356,144 368,166 334,174', shade: 0.55 },
  { points: '292,158 334,174 304,186', shade: 0.44, warm: true },
  { points: '334,174 352,202 326,216', shade: 0.58 },
  { points: '334,174 326,216 304,186', shade: 0.36 },

  // Gujarat & West Coast
  { points: '58,194 116,196 92,232', shade: 0.46 },
  { points: '58,194 92,232 38,218', shade: 0.6 },
  { points: '38,218 92,232 62,250', shade: 0.35, warm: true },

  // Central India (MP, Chhattisgarh, Odisha)
  { points: '138,154 162,188 116,196', shade: 0.52 },
  { points: '116,196 162,188 158,232', shade: 0.4 },
  { points: '116,196 158,232 92,232', shade: 0.64 },
  { points: '162,188 214,182 212,216', shade: 0.34 },
  { points: '162,188 212,216 158,232', shade: 0.56 },
  { points: '212,216 250,214 252,254', shade: 0.66 },
  { points: '212,216 252,254 202,262', shade: 0.44 },
  { points: '158,232 212,216 202,262', shade: 0.52, warm: true },

  // Maharashtra, Telangana, Andhra
  { points: '92,232 158,232 142,276', shade: 0.48 },
  { points: '92,232 142,276 92,282', shade: 0.62 },
  { points: '158,232 202,262 142,276', shade: 0.36 },
  { points: '142,276 202,262 198,298', shade: 0.58 },
  { points: '202,262 252,254 218,292', shade: 0.42 },
  { points: '202,262 218,292 198,298', shade: 0.54 },
  { points: '92,282 142,276 112,318', shade: 0.5 },
  { points: '142,276 198,298 164,328', shade: 0.44, warm: true },
  { points: '142,276 164,328 112,318', shade: 0.32 },
  { points: '198,298 218,292 192,334', shade: 0.6 },
  { points: '198,298 192,334 164,328', shade: 0.46 },

  // South India (Karnataka, Kerala, TN)
  { points: '112,318 164,328 134,358', shade: 0.58 },
  { points: '112,318 134,358 118,358', shade: 0.42 },
  { points: '164,328 192,334 182,374', shade: 0.5 },
  { points: '164,328 182,374 134,358', shade: 0.38 },
  { points: '134,358 182,374 156,412', shade: 0.64, warm: true },
  { points: '118,358 134,358 156,412', shade: 0.46 },

  // Andaman & Nicobar subtle cluster
  { points: '304,350 314,358 308,376', shade: 0.55 },
  { points: '308,376 318,392 310,404', shade: 0.48 },
];

export function IndiaLowPolyMap({ company, darkMode, onClose, onSearchByCin }: IndiaLowPolyMapProps) {
  const [copied, setCopied] = useState(false);
  const pin = STATE_COORDS[company.state] ?? { x: 168, y: 242 };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(company.company_number);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Ignore clipboard failure
    }
  };

  return (
    <aside className="map-panel" aria-label={`Location map for ${company.name}`}>
      <div className="map-panel-header">
        <div>
          <span className="map-eyebrow">Registered Jurisdiction</span>
          <h3 className="map-state-title">{company.state}</h3>
        </div>
        <button
          type="button"
          className="map-close-button"
          onClick={onClose}
          aria-label="Close map panel"
        >
          ×
        </button>
      </div>

      <div className="map-canvas-wrap">
        <svg
          viewBox="0 0 400 436"
          className="india-poly-svg"
          role="img"
          aria-label={`Low-poly map of India highlighting ${company.state}`}
        >
          {/* Subtle geometric coordinate crosshairs following the selected pin */}
          <line
            x1={pin.x}
            y1={14}
            x2={pin.x}
            y2={422}
            className="map-crosshair"
          />
          <line
            x1={22}
            y1={pin.y}
            x2={378}
            y2={pin.y}
            className="map-crosshair"
          />

          {/* Low-poly India facets */}
          <g className="india-facets">
            {INDIA_FACETS.map((facet, idx) => {
              const fill = facet.warm
                ? darkMode
                  ? `rgba(255, 122, 41, ${(0.06 + facet.shade * 0.08).toFixed(3)})`
                  : `rgba(232, 93, 4, ${(0.045 + facet.shade * 0.06).toFixed(3)})`
                : darkMode
                  ? `rgba(250, 249, 245, ${(0.03 + facet.shade * 0.06).toFixed(3)})`
                  : `rgba(28, 27, 24, ${(0.03 + facet.shade * 0.065).toFixed(3)})`;
              const stroke = facet.warm
                ? darkMode
                  ? 'rgba(255, 148, 82, 0.34)'
                  : 'rgba(232, 93, 4, 0.22)'
                : darkMode
                  ? 'rgba(250, 249, 245, 0.18)'
                  : 'rgba(28, 27, 24, 0.16)';
              return (
                <polygon
                  key={idx}
                  points={facet.points}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth="0.9"
                />
              );
            })}
          </g>

          {/* Animated location pin */}
          <g
            className="map-pin-group"
            style={{ transform: `translate(${pin.x}px, ${pin.y}px)` }}
          >
            <circle r="22" className="pin-halo pin-halo-outer" />
            <circle r="12" className="pin-halo pin-halo-inner" />
            <path
              d="M0,-28 C-9,-28 -15,-21 -15,-12 C-15,-2 0,1 0,1 C0,1 15,-2 15,-12 C15,-21 9,-28 0,-28 Z"
              className="pin-body"
              transform="translate(0, -1)"
            />
            <circle cx="0" cy="-13" r="4.5" className="pin-core" />
            <circle cx="0" cy="0" r="3" className="pin-anchor" />
          </g>

          {/* State pill label positioned neatly beside pin */}
          <g
            className="map-pin-label-group"
            style={{
              transform: `translate(${pin.x > 255 ? pin.x - 12 : pin.x + 16}px, ${pin.y + 4}px)`,
            }}
          >
            <text
              textAnchor={pin.x > 255 ? 'end' : 'start'}
              className="map-pin-label"
            >
              {company.state}
            </text>
          </g>
        </svg>
      </div>

      {/* Selected company editorial snapshot */}
      <div className="map-company-details">
        <div className="map-company-name">{company.name}</div>
        {company.old_name && (
          <div className="map-company-old">Formerly: {company.old_name}</div>
        )}

        <div className="map-company-cin-row">
          <code className="cin-code">{company.company_number}</code>
          <button type="button" className="subtle-pill-btn" onClick={handleCopy}>
            {copied ? 'Copied' : 'Copy CIN'}
          </button>
        </div>

        <dl className="map-meta-grid">
          <div>
            <dt>Status</dt>
            <dd>
              <span className={`status-badge tone-${company.status_tone}`}>{company.status}</span>
            </dd>
          </div>
          <div>
            <dt>Incorporated</dt>
            <dd>{company.incorporated}</dd>
          </div>
          <div>
            <dt>Paid-up Capital</dt>
            <dd>{company.capital_display}</dd>
          </div>
          <div>
            <dt>Confidence</dt>
            <dd>{(company.similarity_score * 100).toFixed(1)}%</dd>
          </div>
        </dl>

        <div className="map-panel-actions">
          <button
            type="button"
            className="text-action-button"
            onClick={() => onSearchByCin(company.company_number)}
          >
            Verify exact CIN →
          </button>
        </div>
      </div>
    </aside>
  );
}
