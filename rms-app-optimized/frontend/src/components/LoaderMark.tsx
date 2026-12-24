/**
 * Animated loading mark — the product cube: three faces assemble, then the cube floats
 * inside a faint orbit. Decorative; the loader text around it carries the semantics.
 * Pure CSS animation (no JS loops); see the `.loader-mark` rules in index.css.
 *
 * Memoized because the splash screens re-render while data settles and messages rotate;
 * a stable subtree lets the entrance animation play once, uninterrupted.
 */
import { memo } from "react";

export const LoaderMark = memo(function LoaderMark() {
  return (
    <div className="loader-mark" aria-hidden="true">
      <svg viewBox="0 0 160 160" role="presentation" focusable="false" xmlns="http://www.w3.org/2000/svg">
        <circle className="lm-orbit" cx="80" cy="80" r="74" />
        <g className="lm-cube">
          <path className="lm-face lm-top" d="M32 56 L80 32 L128 56 L80 80 Z" />
          <path className="lm-face lm-left" d="M32 56 V104 L80 128 V80 Z" />
          <path className="lm-face lm-right" d="M128 56 V104 L80 128 V80 Z" />
        </g>
        <circle className="lm-runner" cx="80" cy="6" r="4" />
      </svg>
    </div>
  );
});
