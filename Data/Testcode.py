import numpy as np
import pandas as pd
from pathlib import Path

script_dir = Path("HistoricalIncomeTaxRatesandBrackets,1862-2025_LOCAL_1424.csv").resolve().parent
file_path = script_dir / "data" / "HistoricalIncomeTaxRatesandBrackets,1862-2025_LOCAL_1424.csv"
df1 = pd.read_csv(file_path, na_values="NaN", nrows=7)


RATE_COL = "Married Filing Jointly (Rates/Brackets)"
THRESH_COL = "Unnamed: 2" 


def parse_rate(s):
    return float(str(s).strip().rstrip("%"))


def parse_money(s):
    s = str(s).strip()
    if s in ("", "nan", "NaN"):
        return None
    return int(s.replace("$", "").replace(",", ""))


baseline_rates = [parse_rate(v) for v in df1[RATE_COL].tolist()]
lowers = [parse_money(v) for v in df1[THRESH_COL].tolist()]
lowers = [0 if x is None else x for x in lowers]

uppers = []
for i in range(len(lowers)):
    if i + 1 < len(lowers):
        uppers.append(lowers[i + 1])
    else:
        uppers.append(np.inf)

rng_data = np.random.default_rng(seed=42)
N_HOUSEHOLDS = 5000

def make_incomes(n=5000, mean=65000.0, std=None, income_range=None, seed=42):
    rng = np.random.default_rng(seed)
    choice = input("Press Enter for default, or type 'normal' or 'range': ").strip().lower()

    if choice == "":
        sigma = 0.9
        target_mean = 40000.0
        mu = np.log(target_mean) - 0.5 * (sigma ** 2)
        return rng.lognormal(mean=mu, sigma=sigma, size=n)

    if choice in ("range", "r"):
        if income_range is None:
            low_str = input("Min income (default 15000): ").strip()
            high_str = input("Max income (default 200000): ").strip()
            low = float(low_str) if low_str != "" else 15000.0
            high = float(high_str) if high_str != "" else 200000.0
        else:
            low, high = income_range
        return rng.uniform(low, high, size=n)

    if choice in ("normal", "norm", "n", "std"):
        mean_str = input(f"Mean income (default {mean}): ").strip()
        std_str = input("Std dev (default = 25000): ").strip()
        m = float(mean_str) if mean_str != "" else float(mean)
        s = float(std_str) if std_str != "" else (25000.0 if std is None else float(std))
        return np.maximum(0.0, rng.normal(m, s, size=n))

    raise ValueError(f"Unknown option '{choice}'. Press Enter for default, or type 'normal' or 'range'.")


incomes = make_incomes()


def tax_due(income, rates, lowers, uppers):
    total = 0.0
    for rate, lo, hi in zip(rates, lowers, uppers):
        if income <= lo:
            break
        total += (rate / 100.0) * (min(income, hi) - lo)
    return total


baseline_revenue = sum(tax_due(inc, baseline_rates, lowers, uppers) for inc in incomes)
def revenue_objective(state):
    new_rev = sum(tax_due(inc, state, lowers, uppers) for inc in incomes)
    revenue_dev = abs(new_rev - baseline_revenue) / baseline_revenue
    rate_spread = max(state) - min(state)
    return -(rate_spread + 100.0 * revenue_dev)
    #Maybe do Tax Returns
    #Survival Income = Income - Tax_Cost
    #Income - Static
    #Avg_SI = sum(Surival_Income) / N_Households

def summarize_survival_income(state, poverty_line=25000.0):
    survival_incomes = np.array([inc - tax_due(inc, state, lowers, uppers) for inc in incomes])
    above_25k_pct = float(np.mean(survival_incomes >= poverty_line)) * 100.0
    avg_survival = float(np.mean(survival_incomes))

    new_rev = float(np.sum(incomes - survival_incomes))
    rev_change_pct = (new_rev - baseline_revenue) / baseline_revenue * 100.0
    print(f"Households at/above ${poverty_line:,.0f} after tax: {above_25k_pct:.2f}%")
    print(f"Average survival income: ${avg_survival:,.2f}")
    print(f"Total tax revenue change: {rev_change_pct:+.2f}%")

def print_progress(gen, total_gens, best_score, best_member, poverty_line=25000.0, every=10):
    if best_member is None:
        return
    if gen % every != 0 and gen + 1 != total_gens:
        return
    taxes = [tax_due(inc, best_member, lowers, uppers) for inc in incomes]
    new_rev = sum(taxes)
    rev_pct = (new_rev - baseline_revenue) / baseline_revenue * 100.0
    above_pct = (sum(1 for inc, t in zip(incomes, taxes) if inc - t >= poverty_line) / len(incomes)) * 100.0
    rates_str = ", ".join(f"{r:.1f}%" for r in best_member)
    print(
        f"Gen {gen:3d}/{total_gens} | Best: {best_score:8.2f} | "
        f"Rev Δ: {rev_pct:+6.2f}% | >=${poverty_line:,.0f}: {above_pct:5.1f}% | "
        f"Rates: [{rates_str}]"
    )

def poverty_objective(state, poverty_line=25000.0):
    survival_incomes = [inc - tax_due(inc, state, lowers, uppers) for inc in incomes]
    new_rev = sum(inc - surv for inc, surv in zip(incomes, survival_incomes))

    revenue_dev = abs(new_rev - baseline_revenue) / baseline_revenue
    rate_spread = max(state) - min(state)
    below_rate = sum(1 for surv in survival_incomes if surv > poverty_line) / len(survival_incomes)

    return -(120.0 * revenue_dev - 500.0 * below_rate -0.2 * rate_spread)


    


class problem:

    def __init__(self, initial_population, objective_function, mutation_probability,
                 fitness_goal, gene_min=0.0, gene_max=50.0, rng=None):
        self.population = initial_population
        self.objective_function = objective_function
        self.mutation_probability = mutation_probability
        self.fitness_goal = fitness_goal
        self.gene_min = gene_min
        self.gene_max = gene_max
        self.rng = rng if rng is not None else np.random.default_rng()

    def fitness(self):
        scores = [self.objective_function(m) for m in self.population]
        min_scores = min(scores)
        max_scores = max(scores)
        if max_scores != min_scores:
            buffer = (max_scores - min_scores) * 0.05
        else:
            buffer = 1e-6
        adjusted = [(s - min_scores) + buffer for s in scores]
        total = sum(adjusted)
        p_reproduce = [a / total for a in adjusted]
        return p_reproduce

    def reproduce(self, parent1, parent2):
        k = self.rng.integers(1, len(parent1))
        child = list(parent1[:k]) + list(parent2[k:])
        return child

    def mutate(self, child):
        if self.rng.uniform(0, 1) < self.mutation_probability:
            index = self.rng.integers(0, len(child))
            new_value = float(self.rng.uniform(self.gene_min, self.gene_max))
            child[index] = max(0.0,new_value)
        return child


def genetic_algorithm(genetic_problem, num_generations, every = 1):
    pop_size = len(genetic_problem.population)
    rng = genetic_problem.rng

    best_member = None
    best_score = -float("inf")
    generation_found = None
    history_best = []
    history_avg = []

    for gen in range(int(num_generations)):
        scores = [genetic_problem.objective_function(m) for m in genetic_problem.population]

        gen_best_idx = int(np.argmax(scores))
        gen_best_score = scores[gen_best_idx]
        gen_best_member = genetic_problem.population[gen_best_idx]

        if gen_best_score > best_score:
            best_score = gen_best_score
            best_member = list(gen_best_member)

        history_best.append(best_score)
        history_avg.append(float(np.mean(scores)))

        print_progress(gen, int(num_generations), best_score, best_member, every=every)

        if best_score >= genetic_problem.fitness_goal:
            generation_found = gen
            break

        p = genetic_problem.fitness()

        new_population = []
        for _ in range(pop_size):
            i1, i2 = rng.choice(pop_size, size=2, replace=True, p=p)
            parent1 = genetic_problem.population[int(i1)]
            parent2 = genetic_problem.population[int(i2)]
            child = genetic_problem.reproduce(parent1, parent2)
            child = genetic_problem.mutate(child)
            new_population.append(child)

        genetic_problem.population = new_population

    return {
        "best_member": best_member,
        "best_score": best_score,
        "generation_found": generation_found,
        "history_best": history_best,
        "history_avg": history_avg,
    }

if __name__ == "__main__":
    POP_SIZE = 50
    N_GENERATIONS = 250
    MUTATION_PROB = 0.25
    FITNESS_GOAL = -1.0

    rng = np.random.default_rng(seed=123)

    initial_population = []
    for _ in range(POP_SIZE):
        candidate = [max(0.0, r + rng.normal(0, 5.0)) for r in baseline_rates]
        initial_population.append(candidate)

    tax_problem = problem(
    initial_population=initial_population,
    objective_function=poverty_objective,
    mutation_probability=MUTATION_PROB,
    fitness_goal=np.inf,
    gene_min=-20.0,
    gene_max=60.0,
    rng=rng,
)
    result = genetic_algorithm(tax_problem, N_GENERATIONS)

    baseline_str = ", ".join(["{}%".format(round(r, 1)) for r in baseline_rates])
    best_str = ", ".join(["{}%".format(round(r, 1)) for r in result["best_member"]])
    print("Baseline rates:        " + baseline_str)
    print("Best candidate rates:  " + best_str)

    print("Baseline")
    summarize_survival_income(baseline_rates)

    print("Best Candidate")
    summarize_survival_income(result["best_member"])
#Mutation Rate too low
#Parent Splicing too low
#Maybe not enough variation chances
#Add Convergence Detection