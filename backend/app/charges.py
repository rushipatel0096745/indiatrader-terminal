from __future__ import annotations

from .models import AssetClass, ChargesBreakdown, Instrument, ProductType, Side


def calculate_indian_charges(
    instrument: Instrument,
    side: Side,
    product: ProductType,
    quantity: int,
    price: float,
) -> ChargesBreakdown:
    """
    Realistic Indian market transaction charges (Zerodha/Dhan-like discount broker schedule).
    All values rounded to 2 decimal places.
    """
    turnover = abs(quantity) * price
    if turnover <= 0:
        return ChargesBreakdown()

    # 1. Brokerage
    if instrument.asset_class == AssetClass.EQUITY and product == ProductType.CNC:
        brokerage = 0.0  # Zero delivery brokerage at major Indian discount brokers
    elif instrument.asset_class == AssetClass.OPTIONS:
        brokerage = 20.0
    else:
        brokerage = min(20.0, turnover * 0.0003)

    # 2. STT (Securities Transaction Tax)
    if instrument.asset_class == AssetClass.EQUITY:
        if product == ProductType.CNC:
            stt = turnover * 0.001  # 0.1% on both buy and sell
        else:
            stt = turnover * 0.00025 if side == Side.SELL else 0.0  # 0.025% on sell side
    elif instrument.asset_class == AssetClass.FUTURES:
        stt = turnover * 0.0002 if side == Side.SELL else 0.0  # 0.02% on sell side
    elif instrument.asset_class == AssetClass.OPTIONS:
        stt = turnover * 0.001 if side == Side.SELL else 0.0
    else:
        # Spot index paper simulation uses futures-like intraday cost
        stt = turnover * 0.0002 if side == Side.SELL else 0.0

    # 3. Exchange Transaction Charges (NSE approx)
    if instrument.asset_class == AssetClass.EQUITY:
        exchange_txn = turnover * 0.0000297
    elif instrument.asset_class == AssetClass.FUTURES:
        exchange_txn = turnover * 0.0000173
    elif instrument.asset_class == AssetClass.OPTIONS:
        exchange_txn = turnover * 0.0003503
    else:
        exchange_txn = turnover * 0.0000173

    # 4. SEBI Turnover Fee (₹10 per crore = 0.000001)
    sebi_fee = turnover * 0.000001

    # 5. Stamp Duty (Buy side only)
    if side == Side.BUY:
        if instrument.asset_class == AssetClass.EQUITY and product == ProductType.CNC:
            stamp_duty = turnover * 0.00015  # 0.015%
        elif instrument.asset_class in (AssetClass.EQUITY, AssetClass.OPTIONS):
            stamp_duty = turnover * 0.00003  # 0.003%
        else:
            stamp_duty = turnover * 0.00002  # 0.002% for futures
    else:
        stamp_duty = 0.0

    # 6. GST (18% on brokerage + SEBI + exchange txn charges)
    gst = 0.18 * (brokerage + sebi_fee + exchange_txn)

    total = brokerage + stt + exchange_txn + sebi_fee + stamp_duty + gst

    return ChargesBreakdown(
        brokerage=round(brokerage, 2),
        stt=round(stt, 2),
        exchange_txn=round(exchange_txn, 2),
        sebi_fee=round(sebi_fee, 2),
        stamp_duty=round(stamp_duty, 2),
        gst=round(gst, 2),
        total=round(total, 2),
    )
