# Loop19Contracts

TLC reached 265 states and 384 steps. The chart draws 8 states and 10 arrows.
The chart does not draw 120 steps that stay in one chart state.

## EvaluationAfterLock breaks
The shortest path has 3 steps:
0. ready
1. classify snapshot: snapshot captured
2. join exact key; separate outcome: joined | missing
3. read holdout: holdout before lock

## Rules that hold
TypeOK, NoDeadlock

