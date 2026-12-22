import { FLAG_DEFINITIONS } from "~lib/flags";
import { useFlags } from "../../store/flags";

export default function FeatureFlags() {
  const { isEnabled, setFlag } = useFlags();

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Feature Flags</h1>
      <div className="space-y-4">
        {FLAG_DEFINITIONS.map((def) => {
          const enabled = isEnabled(def.key);
          return (
            <div
              key={def.key}
              className="flex flex-row items-center justify-between p-4 border rounded-lg"
            >
              <div>
                <div className="font-bold text-sm">{def.name}</div>
                <div className="text-xs">{def.description}</div>
              </div>
              <button onClick={() => setFlag(def.key, !enabled)}>
                {enabled ? "Disable" : "Enable"}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
