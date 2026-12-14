from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


WORKBOOK = Path(__file__).resolve().parent / "ABN Transacties.xlsx"
TRANSFER_DETAILS = ["DEGIRO", "Laaken", "Savings ABN"]


@st.cache_data(max_entries=2)
def load_workbook(path, modified):
    return pd.read_excel(
        path,
        sheet_name=["Main", "Savings", "Totals"],
        dtype={"MARF": "string", "OFFSET DESCRIPTION": "string"},
    )


def euro(value):
    return f"€ {value:,.2f}"


def cash_flow(data):
    personal = data["PERSONAL AMOUNT"]
    income = personal.clip(lower=0).sum()
    expenses = personal.clip(upper=0).sum()
    return income, expenses, income + expenses


st.title("ABN AMRO")

try:
    sheets = load_workbook(WORKBOOK, WORKBOOK.stat().st_mtime_ns)
except (OSError, ValueError) as error:
    st.error(f"Could not load ABN Transacties.xlsx: {error}")
    st.stop()

transactions = sheets["Main"]
balances = sheets["Totals"]
transactions["transactiondate"] = pd.to_datetime(transactions["transactiondate"])
balances["Date"] = pd.to_datetime(balances["Date"])
if transactions.empty:
    st.warning("The workbook contains no main account transactions.")
    st.stop()

current_year = pd.Timestamp.now().year
years = sorted(set(transactions["transactiondate"].dt.year.unique()) | {current_year})

overview_tab, timeline_tab, transactions_tab = st.tabs(
    ["Overview", "Timeline", "Transactions"]
)

with overview_tab:
    st.header("Overview")
    latest_transaction = transactions["transactiondate"].max()
    overview_year = st.pills(
        "Years", years, default=latest_transaction.year, key="abn_overview_year"
    )
    overview_month = st.pills(
        "Months",
        list(range(1, 13)),
        default=latest_transaction.month,
        format_func=lambda value: pd.Timestamp(year=2000, month=value, day=1).strftime("%B"),
        key="abn_overview_month",
    )
    if overview_year is None:
        st.info("Select a year.")

    month_transactions = transactions[
        transactions["transactiondate"].dt.year == overview_year
    ]
    month_balances = balances[
        balances["Date"].dt.year == overview_year
    ].sort_values("Date")
    if overview_month is not None:
        month_transactions = month_transactions[
            month_transactions["transactiondate"].dt.month == overview_month
        ]
        month_balances = month_balances[month_balances["Date"].dt.month == overview_month]
    detailed = st.selectbox(
        "Detailed category",
        sorted(transactions["DETAILED"].dropna().unique()),
        index=None,
        placeholder="All categories",
        key="abn_overview_detailed",
    )
    if detailed is not None:
        month_transactions = month_transactions[month_transactions["DETAILED"] == detailed]
    month_flow = month_transactions[
        ~month_transactions["DETAILED"].isin(TRANSFER_DETAILS)
    ]
    income, expenses, saved = cash_flow(month_flow)

    with st.container(border=True):
        st.subheader("Balance")
        if month_balances.empty:
            st.info("No balance snapshot is available for the selected period.")
        else:
            latest = month_balances.iloc[-1]
            with st.container(horizontal=True):
                st.metric("Total balance", euro(latest["Endsaldo_Totals"]), border=True)
                st.metric("Debit balance", euro(latest["Endsaldo_main"]), border=True)
                st.metric("Savings balance", euro(latest["Endsaldo_savings"]), border=True)
            st.caption(f"Account-wide balances as of {latest['Date']:%d %B %Y}; not filtered by category.")
    with st.container(border=True):
        st.subheader("Cash flow")
        with st.container(horizontal=True):
            st.metric("Saved", euro(saved), border=True)
            st.metric("Income", euro(income), border=True)
            st.metric("Expenses", euro(expenses), border=True)
    st.caption(
        "Income, expenses and saved use personal amounts and exclude transfers "
        "to DEGIRO, Laaken and ABN savings."
    )

    st.subheader("Daily cash flow")
    daily = (
        month_flow.groupby(["transactiondate", "DETAILED"], as_index=False)["PERSONAL AMOUNT"]
        .sum()
    )
    if daily.empty:
        st.info("No cash flow for the selected period.")
    else:
        figure = go.Figure()
        for detail, group in daily.groupby("DETAILED"):
            figure.add_bar(
                x=group["transactiondate"],
                y=group["PERSONAL AMOUNT"],
                name=detail,
            )
        running = daily.groupby("transactiondate")["PERSONAL AMOUNT"].sum().cumsum()
        figure.add_scatter(
            x=running.index, y=running.values, name="Running total", mode="lines+markers"
        )
        figure.update_layout(barmode="relative", yaxis_title="Amount (€)", xaxis_title="Date")
        st.plotly_chart(figure, key="abn_daily_flow", alt="Daily personal cash flow and running total")

    income_col, expense_col = st.columns(2)
    for column, title, values in [
        (income_col, "Income", month_flow[month_flow["PERSONAL AMOUNT"] > 0]),
        (expense_col, "Expenses", month_flow[month_flow["PERSONAL AMOUNT"] < 0]),
    ]:
        with column:
            st.subheader(title)
            breakdown = values.groupby("DETAILED", as_index=False)["PERSONAL AMOUNT"].sum()
            breakdown["PERSONAL AMOUNT"] = breakdown["PERSONAL AMOUNT"].abs()
            if breakdown.empty:
                st.info(f"No {title.lower()} for the selected period.")
            else:
                fig = px.pie(breakdown, values="PERSONAL AMOUNT", names="DETAILED", hole=0.55)
                st.plotly_chart(fig, key=f"abn_{title.lower()}_breakdown", alt=f"{title} by detailed category")

    st.subheader("Selected transactions")
    st.dataframe(
        month_transactions[
            ["transactiondate", "NAME", "amount", "PERSONAL AMOUNT", "DETAILED"]
        ].sort_values("transactiondate", ascending=False),
        hide_index=True,
        alt="Transactions for the selected period",
    )

with timeline_tab:
    st.header("Cash flow timeline")
    timeline_years = st.pills(
        "Years", years, selection_mode="multi", default=[current_year], key="abn_timeline_years"
    )
    if not timeline_years:
        st.info("Select at least one year.")
    else:
        filtered = transactions[
            transactions["transactiondate"].dt.year.isin(timeline_years)
            & ~transactions["DETAILED"].isin(TRANSFER_DETAILS)
        ].copy()
        st.caption(
            "Personal amounts exclude transfers to DEGIRO, Laaken and ABN savings. "
            "Monthly averages include months with no transactions within the workbook's date range."
        )
        if filtered.empty:
            st.info("No cash flow in the selected period.")
        else:
            filtered["Month"] = filtered["transactiondate"].dt.to_period("M").dt.to_timestamp()
            filtered["Income"] = filtered["PERSONAL AMOUNT"].clip(lower=0)
            filtered["Expenses"] = filtered["PERSONAL AMOUNT"].clip(upper=0)
            months = pd.date_range(
                transactions["transactiondate"].min().replace(day=1),
                transactions["transactiondate"].max().replace(day=1),
                freq="MS",
            )
            months = months[months.year.isin(timeline_years)]
            monthly = filtered.groupby("Month")[["Income", "Expenses"]].sum().reindex(months, fill_value=0)
            monthly["Saved"] = monthly["Income"] + monthly["Expenses"]
            with st.container(horizontal=True):
                for label in ["Saved", "Income", "Expenses"]:
                    with st.container(border=True):
                        st.subheader(label)
                        st.metric(f"Total {label.lower()}", euro(monthly[label].sum()))
                        st.metric(f"Average {label.lower()} per month", euro(monthly[label].mean()))

            fig = go.Figure()
            fig.add_bar(x=monthly.index, y=monthly["Income"], name="Income", marker_color="green")
            fig.add_bar(x=monthly.index, y=monthly["Expenses"], name="Expenses", marker_color="red")
            fig.add_scatter(
                x=monthly.index, y=monthly["Saved"], name="Saved",
                mode="lines+markers", line=dict(color="black"),
            )
            fig.update_layout(
                barmode="relative", xaxis_title="Month", yaxis_title="Amount (€)", hovermode="x unified"
            )
            st.plotly_chart(fig, key="abn_timeline", alt="Monthly income, expenses and saved")

with transactions_tab:
    st.header("Transactions")
    account = st.selectbox("Account", ["Main", "Savings"], key="abn_transaction_account")
    account_data = sheets[account].sort_values("transactiondate", ascending=False)
    st.dataframe(account_data, hide_index=True, alt=f"{account} account transactions")

