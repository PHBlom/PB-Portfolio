from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


WORKBOOK = Path(__file__).resolve().parent / "degiro.xlsx"
TRADE_PATTERN = r"^(Koop|Verkoop) ([\d.,]+) @ ([\d.,]+) ([A-Z]{3})$"
TRADE_COSTS = ["DEGIRO Transactiekosten en/of kosten van derden", "Transactiebelasting"]


@st.cache_data(max_entries=2)
def load_statement(path, modified):
    return pd.read_excel(path, sheet_name="Rekeningoverzicht")


def dutch_number(value):
    return float(value.replace(".", "").replace(",", "."))


def calculate_portfolio(statement):
    data = statement.copy()
    data["Date"] = pd.to_datetime(data["Datum"] + " " + data["Tijd"], dayfirst=True)
    data["Cash change"] = pd.to_numeric(data["Unnamed: 8"], errors="raise")
    trade_mask = data["Omschrijving"].str.match(r"^(Koop|Verkoop) ", na=False)
    trades = data.loc[trade_mask].copy()
    parsed = trades["Omschrijving"].str.extract(TRADE_PATTERN)
    if trades.empty or parsed.isna().any().any():
        raise ValueError("No trades found or a trade description has an unsupported format.")
    if trades[["ISIN", "Product", "Order Id", "Mutatie", "Cash change"]].isna().any().any():
        raise ValueError("A trade is missing its product, ISIN, order ID, currency or amount.")
    trades["Side"] = parsed[0]
    trades["Quantity"] = parsed[1].map(dutch_number)
    trades["Trade currency"] = parsed[3]
    if (trades["Quantity"] <= 0).any() or (trades["Trade currency"] != trades["Mutatie"]).any():
        raise ValueError("A trade has an invalid quantity or inconsistent currency.")

    cost_mask = data["Omschrijving"].str.startswith(tuple(TRADE_COSTS), na=False)
    costs = data.loc[cost_mask].copy()
    if costs[["Order Id", "Mutatie", "Cash change"]].isna().any().any():
        raise ValueError("A transaction cost is missing its order, currency or amount.")
    if not costs["Mutatie"].eq("EUR").all():
        raise ValueError("Transaction costs include a currency other than EUR.")
    if not costs["Order Id"].isin(trades["Order Id"]).all():
        raise ValueError("A transaction cost cannot be matched to a trade.")
    order_costs = -costs.groupby("Order Id")["Cash change"].sum()
    order_groups = trades.groupby("Order Id", sort=False)
    for column in ["ISIN", "Side", "Trade currency"]:
        if order_groups[column].nunique().gt(1).any():
            raise ValueError(f"An order contains multiple values for {column}.")

    trades["EUR value"] = trades["Cash change"]
    for order_id, group in order_groups:
        if group["Trade currency"].iloc[0] == "EUR":
            continue
        conversions = data[
            data["Order Id"].eq(order_id)
            & data["Omschrijving"].isin(["Valuta Debitering", "Valuta Creditering"])
        ]
        eur = conversions[conversions["Mutatie"].eq("EUR")]["Cash change"]
        foreign = conversions[conversions["Mutatie"].eq(group["Trade currency"].iloc[0])]["Cash change"]
        if eur.empty or foreign.empty or abs(foreign.sum() + group["Cash change"].sum()) > 0.02:
            raise ValueError("A foreign-currency trade cannot be matched to its EUR conversion.")
        if abs(group["Cash change"].sum()) < 1e-10:
            raise ValueError("A foreign-currency trade has no cash value.")
        trades.loc[group.index, "EUR value"] = (
            eur.sum() * group["Cash change"] / group["Cash change"].sum()
        )

    order_values = trades.groupby("Order Id")["EUR value"].transform(lambda x: x.abs().sum())
    if (order_values <= 0).any():
        raise ValueError("A trade has no EUR value.")
    trades["Costs"] = trades["Order Id"].map(order_costs).fillna(0) * trades["EUR value"].abs() / order_values
    trades["Original row"] = trades.index
    trades = trades.sort_values(["Date", "Original row"], ascending=[True, False])

    positions = {}
    events = []
    for trade in trades.itertuples(index=False, name=None):
        row = dict(zip(trades.columns, trade))
        isin = row["ISIN"]
        position = positions.setdefault(
            isin, {"Asset": row["Product"], "ISIN": isin, "Shares": 0.0, "Invested": 0.0, "Realized profit": 0.0}
        )
        quantity, value, fee = row["Quantity"], row["EUR value"], row["Costs"]
        if (row["Side"] == "Koop" and value >= 0) or (row["Side"] == "Verkoop" and value <= 0):
            raise ValueError("A trade has an unexpected cash-flow direction.")
        realized = 0.0
        if row["Side"] == "Koop":
            position["Shares"] += quantity
            position["Invested"] += -value + fee
        else:
            if quantity > position["Shares"] + 1e-8:
                raise ValueError(f"Sales exceed recorded purchases for ISIN {isin}.")
            released_cost = position["Invested"] * quantity / position["Shares"]
            realized = value - fee - released_cost
            position["Shares"] -= quantity
            position["Invested"] -= released_cost
            position["Realized profit"] += realized
            if abs(position["Shares"]) < 1e-8:
                position["Shares"] = 0.0
                position["Invested"] = 0.0
        events.append({
            "Date": row["Date"], "Asset": row["Product"], "ISIN": isin,
            "Action": "Buy" if row["Side"] == "Koop" else "Sell",
            "Shares": quantity, "Trade value (€)": abs(value),
            "Costs (€)": fee, "Realized profit (€)": realized if row["Side"] == "Verkoop" else None,
        })

    portfolio = pd.DataFrame(positions.values())
    portfolio["Average purchase price (€)"] = (
        portfolio["Invested"] / portfolio["Shares"].where(portfolio["Shares"] > 0)
    )
    portfolio["Ticker"] = "Unavailable"
    portfolio["Current value (€)"] = None
    portfolio["Unrealized profit (€)"] = None
    portfolio = portfolio.rename(columns={"Invested": "Invested (€)", "Realized profit": "Realized profit (€)"})

    connection_costs = data[data["Omschrijving"].str.startswith("DEGIRO Aansluitingskosten", na=False)]
    if connection_costs["Mutatie"].ne("EUR").any() or connection_costs["Cash change"].isna().any():
        raise ValueError("An exchange connectivity cost is missing an EUR amount.")
    total_costs = costs["Cash change"].sum() + connection_costs["Cash change"].sum()
    return portfolio, pd.DataFrame(events), -total_costs


def euro(value):
    return f"€ {value:,.2f}"


st.title("DEGIRO")
try:
    statement = load_statement(WORKBOOK, WORKBOOK.stat().st_mtime_ns)
    portfolio, trades, total_costs = calculate_portfolio(statement)
except (OSError, ValueError, KeyError) as error:
    st.error(f"Could not process degiro.xlsx: {error}")
    st.stop()

overview_tab, timeline_tab, transactions_tab = st.tabs(["Overview", "Timeline", "Transactions"])

with overview_tab:
    st.header("Portfolio overview")
    st.info(
        "Current prices and tickers are not in the statement. Current value, unrealized profit "
        "and total profit are unavailable until price data is provided."
    )
    current = portfolio[portfolio["Shares"] > 0].copy()
    with st.container(border=True):
        st.subheader("Investments")
        with st.container(horizontal=True):
            st.metric("Invested in current holdings", euro(current["Invested (€)"].sum()), border=True)
            st.metric("Current value", "Unavailable", border=True)
            st.metric("Total costs", euro(total_costs), border=True)
    with st.container(border=True):
        st.subheader("Profit")
        with st.container(horizontal=True):
            st.metric("Realized profit", euro(portfolio["Realized profit (€)"].sum()), border=True)
            st.metric("Unrealized profit", "Unavailable", border=True)
            st.metric("Total profit", "Unavailable", border=True)
            st.metric("Total profit %", "Unavailable", border=True)
    st.caption(
        "Invested and average purchase price include allocated buy costs. Realized profit uses "
        "weighted-average EUR cost and includes buy and sell transaction costs and transaction taxes. "
        "Total costs also include exchange connectivity fees; dividends, dividend tax and interest "
        "are not included in profit or costs. Cash and money-market fund conversions are excluded."
    )
    st.subheader("Current holdings")
    columns = [
        "Asset", "Ticker", "ISIN", "Shares", "Average purchase price (€)", "Invested (€)",
        "Current value (€)", "Realized profit (€)", "Unrealized profit (€)",
    ]
    if current.empty:
        st.info("No current holdings were found in the statement.")
    else:
        st.dataframe(current[columns].sort_values("Asset"), hide_index=True, alt="Current holdings and realized profit")
    closed = portfolio[portfolio["Shares"] == 0]
    if not closed.empty:
        st.subheader("Closed holdings")
        st.dataframe(
            closed[["Asset", "Ticker", "ISIN", "Realized profit (€)"]].sort_values("Asset"),
            hide_index=True,
            alt="Realized profit on closed holdings",
        )

with timeline_tab:
    st.header("Realized profit timeline")
    sales = trades[trades["Action"] == "Sell"].copy()
    if sales.empty:
        st.info("No sales are recorded in the statement.")
    else:
        sales["Year"] = sales["Date"].dt.year
        years = sorted(sales["Year"].unique())
        selected_years = st.pills(
            "Years", years, selection_mode="multi", default=years, key="degiro_timeline_years"
        )
        sales = sales[sales["Year"].isin(selected_years)]
        if sales.empty:
            st.info("Select years with recorded sales.")
        else:
            monthly = sales.groupby(pd.Grouper(key="Date", freq="MS"))["Realized profit (€)"].sum().reset_index()
            monthly = monthly[monthly["Date"].dt.year.isin(selected_years)]
            fig = px.bar(monthly, x="Date", y="Realized profit (€)", title="Monthly realized profit")
            st.plotly_chart(fig, key="degiro_realized_timeline", alt="Monthly realized investment profit")
            st.dataframe(
                sales.sort_values("Date", ascending=False),
                hide_index=True,
                alt="Sales and realized profit in the selected years",
            )

with transactions_tab:
    st.header("Investment transactions")
    st.dataframe(
        trades.sort_values("Date", ascending=False),
        hide_index=True,
        alt="Investment purchases and sales",
    )
