import { BRAND_NAME, BRAND_SUFFIX } from "../brand";
import { LoaderMark } from "./LoaderMark";

/**
 * Full-screen branded boot loader. Shown while auth hydrates from a stored token,
 * so the very first frame the user sees is the branded mark — not plain "Loading…".
 * Renders the same loader mark + welcome as the Dashboard's CommandCenterLoader, so the
 * hand-off from boot → dashboard loader is visually seamless (one continuous animation).
 */
export function BrandLoader() {
  return (
    <div className="brand-boot" role="status" aria-live="polite">
      <LoaderMark />
      <div className="cc-wordmark">{BRAND_NAME}<span>{BRAND_SUFFIX}</span></div>
      <div className="cc-welcome">Find work that moves ideas forward</div>
      <div className="cc-line" aria-hidden="true">Gearing up for your best experience</div>
      <div className="cc-bar"><i /></div>
      <span className="sr-only">Application is loading</span>
    </div>
  );
}
