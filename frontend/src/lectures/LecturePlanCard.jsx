import "./LecturePlanCard.css";

function describeVisuals(visualizations) {
  const animations = visualizations.filter((visual) => visual.kind === "animation").length;
  const slides = visualizations.length - animations;
  const parts = [];
  if (animations) parts.push(`${animations} animation${animations === 1 ? "" : "s"}`);
  if (slides) parts.push(`${slides} slide deck${slides === 1 ? "" : "s"}`);
  return parts.join(" · ");
}

export default function LecturePlanCard({ plan }) {
  return (
    <article className="plan-card">
      <header className="plan-header">
        <p className="plan-eyebrow">
          Lecture plan · {plan.total_minutes} min · {plan.modules.length} modules
        </p>
        <h2 className="plan-title">{plan.title}</h2>
        <p className="plan-summary">{plan.summary}</p>
      </header>

      <ol className="plan-modules">
        {plan.modules.map((module, index) => {
          const visuals = describeVisuals(module.visualizations);
          return (
            <li key={index} className="plan-module">
              <span className="plan-module-number">{index + 1}</span>
              <div className="plan-module-body">
                <div className="plan-module-heading">
                  <h3>{module.title}</h3>
                  <span className="plan-module-minutes">{module.minutes} min</span>
                </div>
                <p className="plan-module-goal">{module.goal}</p>
                {visuals && <p className="plan-module-visuals">{visuals}</p>}
              </div>
            </li>
          );
        })}
      </ol>

      <footer className="plan-footer">Plan saved.</footer>
    </article>
  );
}
