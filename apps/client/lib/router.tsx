import React, { useCallback, useEffect, useMemo } from "react";
import {
  Link as RouterLink,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";

type EventListener = (...args: any[]) => void;
const eventListeners = new Map<string, Set<EventListener>>();

const routerEvents = {
  on(event: string, listener: EventListener) {
    if (!eventListeners.has(event)) {
      eventListeners.set(event, new Set());
    }
    eventListeners.get(event)!.add(listener);
  },
  off(event: string, listener: EventListener) {
    eventListeners.get(event)?.delete(listener);
  },
  emit(event: string, ...args: any[]) {
    eventListeners.get(event)?.forEach((fn) => {
      try {
        fn(...args);
      } catch {
        // ignore listener errors
      }
    });
  },
};

type UrlInput =
  | string
  | {
      pathname?: string;
      query?: Record<string, string | number | boolean | undefined | null>;
    };

function resolveUrl(input: UrlInput): string {
  if (typeof input === "string") {
    return input;
  }
  const base = input.pathname || "/";
  if (!input.query) return base;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(input.query)) {
    if (v !== undefined && v !== null) {
      params.set(k, String(v));
    }
  }
  const qs = params.toString();
  return qs ? `${base}?${qs}` : base;
}

export function useRouter() {
  const navigate = useNavigate();
  const location = useLocation();
  const params = useParams();
  const [searchParams] = useSearchParams();

  const searchKey = searchParams.toString();
  const paramsKey = JSON.stringify(params);

  const query = useMemo<Record<string, string | undefined>>(() => {
    const merged: Record<string, string | undefined> = {};
    searchParams.forEach((value, key) => {
      merged[key] = value;
    });
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined) {
        merged[key] = value;
      }
    }
    return merged;
  }, [searchKey, paramsKey]);

  const push = useCallback(
    (url: UrlInput) => {
      const target = resolveUrl(url);
      if (/^https?:\/\//i.test(target)) {
        window.location.assign(target);
        return Promise.resolve(true);
      }
      navigate(target);
      return Promise.resolve(true);
    },
    [navigate]
  );

  const replace = useCallback(
    (url: UrlInput) => {
      const target = resolveUrl(url);
      if (/^https?:\/\//i.test(target)) {
        window.location.replace(target);
        return Promise.resolve(true);
      }
      navigate(target, { replace: true });
      return Promise.resolve(true);
    },
    [navigate]
  );

  const back = useCallback(() => {
    navigate(-1);
  }, [navigate]);

  const reload = useCallback(() => {
    window.location.reload();
  }, []);

  const asPath = `${location.pathname}${location.search}${location.hash}`;

  useEffect(() => {
    routerEvents.emit("routeChangeComplete", asPath);
  }, [asPath]);

  return useMemo(
    () => ({
      pathname: location.pathname,
      asPath,
      query,
      locale: "en",
      isReady: true,
      events: routerEvents,
      push,
      replace,
      back,
      reload,
    }),
    [location.pathname, asPath, query, push, replace, back, reload]
  );
}

export interface LinkProps
  extends Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, "href"> {
  href?: UrlInput;
  to?: string;
  passHref?: boolean;
  legacyBehavior?: boolean;
  prefetch?: boolean;
  replace?: boolean;
}

const Link = React.forwardRef<HTMLAnchorElement, LinkProps>(
  (
    {
      href,
      to,
      passHref: _passHref,
      legacyBehavior: _legacyBehavior,
      prefetch: _prefetch,
      replace,
      children,
      ...rest
    },
    ref
  ) => {
    const target = to ?? (href ? resolveUrl(href) : "/");
    if (/^(https?:\/\/|mailto:|tel:)/i.test(target)) {
      return (
        <a ref={ref} href={target} {...rest}>
          {children}
        </a>
      );
    }
    return (
      <RouterLink ref={ref} to={target} replace={replace} {...rest}>
        {children}
      </RouterLink>
    );
  }
);

Link.displayName = "Link";

export default Link;
