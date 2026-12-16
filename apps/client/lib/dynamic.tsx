import React, { Suspense } from "react";

interface DynamicOptions {
  ssr?: boolean;
  loading?: React.ComponentType;
}

export default function dynamic<P extends object = any>(
  loader: () => Promise<any>,
  options?: DynamicOptions
): React.ComponentType<P> {
  const LazyComponent = React.lazy(async () => {
    const mod = await loader();
    if (mod && typeof mod === "object" && "default" in mod) {
      return mod;
    }
    return { default: mod };
  });

  const Loading = options?.loading;

  return function DynamicWrapper(props: P) {
    return (
      <Suspense fallback={Loading ? <Loading /> : null}>
        <LazyComponent {...(props as any)} />
      </Suspense>
    );
  };
}
