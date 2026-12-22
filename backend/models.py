import json
import re
import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.\-^=]{1,15}$")


class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = v.strip()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError("ユーザー名は3〜32文字の半角英数字・ハイフン・アンダースコアのみ使用できます")
        return cleaned


def _validate_password_strength(v: str) -> str:
    if len(v.encode("utf-8")) > 72:
        raise ValueError("パスワードは72バイト以内にしてください")
    if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
        raise ValueError("パスワードは英字と数字の両方を1文字以上含める必要があります")
    return v


class UserCreate(UserBase):
    password: str = Field(..., min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class UserLogin(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(UserBase):
    id: uuid.UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuthResponse(BaseModel):
    message: str
    user: UserOut
    token_type: str = "bearer"


_PASSKEY_NAME_MAX = 64


def _clean_passkey_name(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    # 制御文字を除去して前後空白を整える
    cleaned = "".join(ch for ch in v if ch.isprintable()).strip()
    return cleaned or None


class PasskeyOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    backed_up: bool = False
    transports: List[str] = []

    model_config = ConfigDict(from_attributes=True)


class PasskeyOptionsResponse(BaseModel):
    challenge_id: uuid.UUID
    options: Dict[str, Any]


class PasskeyRegistrationVerify(BaseModel):
    challenge_id: uuid.UUID
    credential: Dict[str, Any]
    name: Optional[str] = Field(default=None, max_length=_PASSKEY_NAME_MAX)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        return _clean_passkey_name(v)


class PasskeyAuthenticationVerify(BaseModel):
    challenge_id: uuid.UUID
    credential: Dict[str, Any]


class PasskeyRename(BaseModel):
    name: str = Field(..., min_length=1, max_length=_PASSKEY_NAME_MAX)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = _clean_passkey_name(v)
        if not cleaned:
            raise ValueError("パスキー名を入力してください")
        return cleaned


class LoginResponse(BaseModel):
    """パスワードログインの応答。二要素認証が有効な場合は user の代わりに mfa_token を返す。"""

    message: str
    user: Optional[UserOut] = None
    mfa_required: bool = False
    mfa_token: Optional[str] = None
    token_type: str = "bearer"


class MfaLoginRequest(BaseModel):
    mfa_token: str = Field(..., min_length=1, max_length=2048)
    code: Optional[str] = Field(default=None, max_length=16)
    recovery_code: Optional[str] = Field(default=None, max_length=32)


class RecoveryLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    recovery_code: str = Field(..., min_length=1, max_length=32)


class RecoveryLoginResponse(AuthResponse):
    recovery_codes_remaining: int


class ReauthPasswordRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
    code: Optional[str] = Field(default=None, max_length=16)
    recovery_code: Optional[str] = Field(default=None, max_length=32)


class PasswordSetRequest(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class TotpEnableRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=16)


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    qr_svg: str


class SecurityStatus(BaseModel):
    password_login_enabled: bool
    totp_enabled: bool
    totp_enabled_at: Optional[datetime] = None
    passkey_count: int
    synced_passkey_count: int
    recovery_codes_remaining: int
    reauth_expires_at: Optional[datetime] = None
    last_auth_method: Optional[str] = None


class RecoveryCodesResponse(BaseModel):
    recovery_codes: List[str]
    status: SecurityStatus


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    username: Optional[str] = None


class AnalyzeRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=15)
    timeframe: Literal["1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "1wk", "1mo"] = "1d"
    trade_style: Literal["long_hold", "swing", "day"] = "swing"
    jquants_api_key: Optional[str] = Field(default=None, max_length=512)
    gemini_api_key: Optional[str] = Field(default=None, max_length=512)
    is_jp_stock: bool = False

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not _SYMBOL_RE.match(cleaned):
            raise ValueError("銘柄コードの形式が不正です（半角英数字および . - ^ = のみ15文字以内）")
        return cleaned

    @field_validator("jquants_api_key", "gemini_api_key")
    @classmethod
    def clean_secret_input(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if any(ch in cleaned for ch in ("\r", "\n")):
            raise ValueError("APIキーに改行文字を含めることはできません")
        return cleaned


class ChartDataPoint(BaseModel):
    time: str
    price: float
    volume: Optional[float] = None
    # 可視化用指標 (Overlay)
    ema9: Optional[float] = None
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    ema75: Optional[float] = None
    ema200: Optional[float] = None
    bollinger_upper: Optional[float] = None
    bollinger_lower: Optional[float] = None


class MacroResult(BaseModel):
    vix: Optional[float] = None
    vix_mode: str = "unknown"  # normal, caution, emergency
    oil_sigma: Optional[float] = None
    gold_sigma: Optional[float] = None
    commodity_alert: bool = False
    market_below_ma75: Optional[bool] = None
    us10y: Optional[float] = None
    usdjpy_trend: float = 0  # 前日比 (%)
    usdjpy_change_20d: Optional[float] = None  # 直近20営業日の騰落率 (%)。+は円安、−は円高
    nasdaq_below_ma75: Optional[bool] = None
    strong_sectors: List[str] = []
    weak_sectors: List[str] = []
    passed: bool = True
    block_reason: Optional[str] = None
    warnings: List[str] = []


class FundamentalResult(BaseModel):
    growth_score: float = 0
    valuation_score: float = 0
    future_score: float = 0  # 将来性・財務健全性スコア (長期保有で重視)
    sub_total: float = 0
    max_score: float = 50  # adjusts by data source and style
    op_income_growth_avg: Optional[float] = None
    per: Optional[float] = None
    forward_per: Optional[float] = None
    pbr: Optional[float] = None
    roe: Optional[float] = None
    # 将来性・財務健全性メトリクス
    revenue_growth: Optional[float] = None
    operating_margin: Optional[float] = None
    earnings_growth: Optional[float] = None
    debt_to_equity: Optional[float] = None
    current_ratio: Optional[float] = None
    free_cash_flow: Optional[float] = None
    analyst_upside_pct: Optional[float] = None
    future_outlook: Optional[str] = None
    data_source: str = "yfinance"  # "J-Quants" | "yfinance" | "取得不可"
    reasons: List[str] = []


class TechnicalResult(BaseModel):
    score: float = 0
    ema9: Optional[float] = None
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    ema75: Optional[float] = None
    ema200: Optional[float] = None
    current_price: Optional[float] = None
    golden_cross: bool = False
    above_ema75: bool = False
    rsi: Optional[float] = None
    bollinger_upper: Optional[float] = None
    bollinger_lower: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    vwap: Optional[float] = None
    volume_surge: bool = False
    volume_ratio: Optional[float] = None
    max_score: float = 40.0
    reasons: List[str] = []


class QualitativeResult(BaseModel):
    score: float = 0
    max_score: float = 20  # 10-40 depending on style and Gemini
    sentiment: str = "neutral"
    news_analyzed: bool = False
    data_source: str = "キーワード"  # "Gemini AI" | "キーワード" | "なし"
    reasons: List[str] = []


class IncomeResult(BaseModel):
    score: float = 0
    max_score: float = 30
    dividend_yield: Optional[float] = None       # 配当利回り (%)
    five_year_avg_yield: Optional[float] = None  # 5年平均配当利回り (%)
    payout_ratio: Optional[float] = None         # 配当性向 (%)
    graham_number: Optional[float] = None        # グレアム指数 (PER × PBR)
    fcf_dividend_coverage: Optional[float] = None  # FCF / 年間配当支払額
    dividend_streak_years: Optional[int] = None    # 減配なし継続年数 (直近)
    dividend_cut_recent: Optional[bool] = None     # 直近の減配有無
    data_source: str = "yfinance"
    reasons: List[str] = []


class ExpectedRange(BaseModel):
    """直近の変動率から見積もった、horizon_days 営業日後の株価の予想レンジ（方向は予想しない）。"""

    horizon_days: int
    low: float
    high: float
    low_pct: float
    high_pct: float
    confidence_pct: int = 80


class SplitEvent(BaseModel):
    date: date
    ratio: float  # 1株→5株の分割は 5.0


class RiskInfo(BaseModel):
    liquidity_ok: Optional[bool] = None
    avg_daily_volume: Optional[float] = None
    trailing_stop_base: Optional[float] = None
    trailing_stop_base_label: str = "損切り目安(−7%)"
    trailing_stop_high: Optional[float] = None
    trailing_stop_high_label: str = "高値から−10%"
    # 日足のスイング・長期だけ算出する。データ不足のときは固定幅の損切り目安になる
    annual_volatility_pct: Optional[float] = None
    expected_ranges: List[ExpectedRange] = []
    stop_is_volatility_based: bool = False
    warnings: List[str] = []


class AccumulationResult(BaseModel):
    score: float = 0              # 先回りスコア (0〜40, クリップ済み)
    max_score: float = 40
    confidence: Optional[float] = None  # 確信度 (%) = 発火条件数 / 有効条件数
    signal_label: Optional[str] = None  # モード別閾値に基づくラベル
    stopped: bool = False               # ストッパー発動でスコア無効化されたか

    # 個別要素のスコア（各要素のウェイト適用後の値）
    divergence_score: float = 0
    sector_gap_score: float = 0
    volatility_squeeze_score: float = 0
    volume_trend_score: float = 0
    early_trend_score: float = 0
    value_growth_score: float = 0

    # ボーナス
    combo_bonus: float = 0

    # 発火条件一覧
    triggered_conditions: List[str] = []
    # ストッパーで除外された理由
    stoppers: List[str] = []
    reasons: List[str] = []

    # 信頼性・分析用フラグ
    is_reliable: bool = True
    has_funda: bool = False
    has_supply: bool = False
    score_momentum: float = 0


class AnalysisResult(BaseModel):
    symbol: str
    symbol_name: Optional[str] = None
    signal: str
    trade_style: str
    total_score: Optional[float] = None
    max_score: float = 100
    normalized_score: Optional[float] = None  # 0-100% 換算スコア
    data_completeness_pct: Optional[float] = None  # 利用可能な分析データの充実度
    analysis_mode: str = "基本モード"
    macro: MacroResult
    fundamental: Optional[FundamentalResult] = None
    technical: Optional[TechnicalResult] = None
    qualitative: Optional[QualitativeResult] = None
    income: Optional[IncomeResult] = None
    accumulation: Optional[AccumulationResult] = None
    risk: Optional[RiskInfo] = None
    chart_data: List[ChartDataPoint] = []
    error: Optional[str] = None

    # 統合判定用・UI要約用追加フィールド
    summary_points: List[str] = []
    future_outlook_label: Optional[str] = None
    l3_l6_divergence: bool = False
    is_near_earnings: bool = False
    sector_flow_match: Optional[bool] = None
    reliability_rating: str = "normal"
    prev_signal: Optional[str] = None
    # 取引時間中は、表示する株価は現在値、判定は basis_date までの確定した足に基づく
    price_is_live: bool = False
    basis_date: Optional[str] = None
    splits: List[SplitEvent] = []  # 取得した株価の期間内にあった株式分割


class SearchResult(BaseModel):
    symbol: str
    name: Optional[str] = None
    exchange: Optional[str] = None
    type: Optional[str] = None


class SearchResponse(BaseModel):
    results: List[SearchResult]


class HistoryCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=32)
    symbol_name: Optional[str] = Field(default=None, max_length=200)
    trade_style: Literal["long_hold", "swing", "day"]
    signal: str = Field(..., min_length=1, max_length=64)
    total_score: Optional[float] = None
    max_score: float = Field(..., ge=0, le=1000)
    analysis_mode: str = Field(..., min_length=1, max_length=64)
    result_json: str = Field(..., min_length=2, max_length=1_000_000)

    @field_validator("result_json")
    @classmethod
    def validate_result_json(cls, v: str) -> str:
        try:
            parsed = json.loads(v)
        except json.JSONDecodeError as exc:
            raise ValueError("result_json は有効なJSON形式である必要があります") from exc
        if not isinstance(parsed, dict):
            raise ValueError("result_json はJSONオブジェクトである必要があります")
        return v


def _assume_utc(value: datetime) -> datetime:
    """SQLite はタイムゾーンを保持しないため、tz なしの日時は UTC として扱う（PostgreSQL は tz 付きで返る）。"""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


UtcDatetime = Annotated[datetime, AfterValidator(_assume_utc)]


class HistorySummary(BaseModel):
    """履歴一覧用。result_json（約18KB）を含めないことで DB の読み出し量と通信量を抑える。"""

    id: uuid.UUID
    user_id: uuid.UUID
    symbol: str
    symbol_name: Optional[str] = None
    trade_style: str
    signal: str
    total_score: Optional[float] = None
    max_score: float
    analysis_mode: str
    created_at: UtcDatetime
    note: Optional[str] = None
    tags: List[str] = []

    model_config = ConfigDict(from_attributes=True)

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, v: Any) -> List[str]:
        """DB には JSON 配列文字列で保存している。"""
        if v is None:
            return []
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                return []
        return [t for t in v if isinstance(t, str)] if isinstance(v, list) else []


NOTE_MAX_LENGTH = 1000
TAG_MAX_LENGTH = 20
TAG_MAX_COUNT = 10
_NOTE_WHITESPACE = {chr(9), chr(10)}  # メモではタブと改行だけ制御文字として残す


class HistoryAnnotate(BaseModel):
    """履歴へのメモ・タグの更新（指定した項目だけ更新する）。"""

    note: Optional[str] = Field(default=None, max_length=NOTE_MAX_LENGTH)
    tags: Optional[List[str]] = Field(default=None, max_length=50)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = "".join(ch for ch in v if ch.isprintable() or ch in _NOTE_WHITESPACE).strip()
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        result: List[str] = []
        for raw in v:
            tag = "".join(ch for ch in str(raw) if ch.isprintable()).strip().lstrip("#").strip()
            if not tag:
                continue
            if len(tag) > TAG_MAX_LENGTH:
                raise ValueError(f"タグは{TAG_MAX_LENGTH}文字以内にしてください")
            if tag not in result:
                result.append(tag)
        if len(result) > TAG_MAX_COUNT:
            raise ValueError(f"タグは{TAG_MAX_COUNT}個までです")
        return result


class LayerDelta(BaseModel):
    key: str
    label: str
    previous: Optional[float] = None
    current: Optional[float] = None
    max_score: Optional[float] = None
    delta: Optional[float] = None


class HistoryComparison(BaseModel):
    """同じ銘柄・同じ投資スタイルの直前の分析との差分。"""

    previous_id: uuid.UUID
    previous_created_at: UtcDatetime
    previous_signal: str
    current_signal: str
    signal_changed: bool
    previous_score_pct: Optional[float] = None
    current_score_pct: Optional[float] = None
    score_delta: Optional[float] = None
    previous_price: Optional[float] = None
    current_price: Optional[float] = None
    price_change_pct: Optional[float] = None
    split_adjusted: bool = False  # previous_price を株式分割後の基準に換算したか
    previous_rsi: Optional[float] = None
    current_rsi: Optional[float] = None
    layers: List[LayerDelta] = []
    new_conditions: List[str] = []
    lost_conditions: List[str] = []


class HistoryOut(HistorySummary):
    result_json: str


class HistoryDetail(HistoryOut):
    comparison: Optional[HistoryComparison] = None


class HistorySaveResponse(HistorySummary):
    comparison: Optional[HistoryComparison] = None


class HistoryTimelinePoint(BaseModel):
    id: uuid.UUID
    created_at: UtcDatetime
    signal: str
    trade_style: str
    score_pct: Optional[float] = None
    price: Optional[float] = None
    rsi: Optional[float] = None


# ===== 答え合わせ（シグナル成績） =====

class PerformanceStats(BaseModel):
    horizon: int
    evaluated: int
    independent: int = 0  # 同じ銘柄で評価期間が重なる分析を1件と数えた件数
    win_rate: Optional[float] = None
    avg_return: Optional[float] = None
    median_return: Optional[float] = None
    best: Optional[float] = None
    worst: Optional[float] = None
    avg_excess: Optional[float] = None      # 市場平均（TOPIX 連動 ETF / SPY）との差の平均
    win_ci_low: Optional[float] = None      # 勝率の99%信頼区間
    win_ci_high: Optional[float] = None
    baseline_rate: Optional[float] = None   # 判定に関係なく、分析した全銘柄で同じ「当たり」になった割合
    verdict: Optional[str] = None           # "insufficient" | "similar" | "better" | "worse"


class RangeAccuracy(BaseModel):
    """分析時に表示した予想レンジに、実際の終値が収まった割合。"""

    horizon: int
    evaluated: int
    hit_rate: Optional[float] = None
    target: int = 80


class PerformanceGroup(BaseModel):
    group: str
    label: str
    count: int
    results: List[PerformanceStats]


class PerformanceReturn(BaseModel):
    horizon: int
    return_pct: Optional[float] = None
    excess_pct: Optional[float] = None


class PerformanceItem(BaseModel):
    history_id: uuid.UUID
    symbol: str
    symbol_name: Optional[str] = None
    signal: str
    group: str
    created_at: UtcDatetime
    base_price: Optional[float] = None
    returns: List[PerformanceReturn]


class MyScorePerformance(BaseModel):
    """マイスコアが閾値以上だった分析を「買い」とみなした場合の成績。"""

    threshold: float
    count: int
    results: List[PerformanceStats]


class PerformanceResponse(BaseModel):
    trade_style: str
    horizons: List[int]
    analyzed_count: int
    symbol_count: int
    truncated: bool
    missing_symbols: List[str] = []
    overall: List[PerformanceStats] = []  # 判定を問わない全体（比較の基準）
    range_accuracy: List[RangeAccuracy] = []
    groups: List[PerformanceGroup]
    items: List[PerformanceItem]
    my_score: Optional[MyScorePerformance] = None


# ===== ウォッチリスト =====

def _clean_symbol(v: str) -> str:
    cleaned = v.strip().upper()
    if not _SYMBOL_RE.match(cleaned):
        raise ValueError("銘柄コードの形式が不正です（半角英数字および . - ^ = のみ15文字以内）")
    return cleaned


def _clean_text(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    cleaned = "".join(ch for ch in v if ch.isprintable() or ch == "\n").strip()
    return cleaned or None


class WatchlistCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=15)
    symbol_name: Optional[str] = Field(default=None, max_length=200)

    _symbol = field_validator("symbol")(classmethod(lambda cls, v: _clean_symbol(v)))
    _name = field_validator("symbol_name")(classmethod(lambda cls, v: _clean_text(v)))


class LatestAnalysis(BaseModel):
    history_id: uuid.UUID
    trade_style: str
    signal: str
    score_pct: Optional[float] = None
    price: Optional[float] = None
    created_at: UtcDatetime


class WatchlistItemOut(BaseModel):
    id: uuid.UUID
    symbol: str
    symbol_name: Optional[str] = None
    created_at: UtcDatetime
    latest: List[LatestAnalysis] = []  # 投資スタイルごとの最新の分析


# ===== 保有銘柄 =====

HOLDING_NOTE_MAX_LENGTH = 200
_MAX_AMOUNT = 1_000_000_000


def _validate_acquired_on(v: Optional[date]) -> Optional[date]:
    if v is not None and v > date.today():
        raise ValueError("取得日に未来の日付は指定できません")
    return v


class HoldingCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=15)
    symbol_name: Optional[str] = Field(default=None, max_length=200)
    quantity: float = Field(..., gt=0, le=_MAX_AMOUNT, allow_inf_nan=False)
    avg_cost: float = Field(..., gt=0, le=_MAX_AMOUNT, allow_inf_nan=False)
    acquired_on: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=HOLDING_NOTE_MAX_LENGTH)

    _symbol = field_validator("symbol")(classmethod(lambda cls, v: _clean_symbol(v)))
    _texts = field_validator("symbol_name", "note")(classmethod(lambda cls, v: _clean_text(v)))
    _acquired = field_validator("acquired_on")(classmethod(lambda cls, v: _validate_acquired_on(v)))


class HoldingUpdate(BaseModel):
    """送られた項目だけ更新する（銘柄コードは変更不可）。"""

    quantity: Optional[float] = Field(default=None, gt=0, le=_MAX_AMOUNT, allow_inf_nan=False)
    avg_cost: Optional[float] = Field(default=None, gt=0, le=_MAX_AMOUNT, allow_inf_nan=False)
    acquired_on: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=HOLDING_NOTE_MAX_LENGTH)

    _texts = field_validator("note")(classmethod(lambda cls, v: _clean_text(v)))
    _acquired = field_validator("acquired_on")(classmethod(lambda cls, v: _validate_acquired_on(v)))


class HoldingOut(BaseModel):
    id: uuid.UUID
    symbol: str
    symbol_name: Optional[str] = None
    currency: str
    quantity: float
    avg_cost: float
    acquired_on: Optional[date] = None
    note: Optional[str] = None
    created_at: UtcDatetime
    cost_basis: float
    current_price: Optional[float] = None
    price_date: Optional[date] = None
    split_factor: float = 1.0  # 登録後の株式分割で換算した倍率（株数・取得単価は換算後の値）
    price_source: Optional[str] = None  # "close"（直近終値）| "analysis"（最新分析時の株価）
    market_value: Optional[float] = None
    unrealized_pl: Optional[float] = None
    unrealized_pl_pct: Optional[float] = None
    latest_signal: Optional[str] = None
    latest_trade_style: Optional[str] = None
    latest_analysis_at: Optional[UtcDatetime] = None
    stop_base: Optional[float] = None
    stop_distance_pct: Optional[float] = None  # 現在値から損切り目安までの距離（%）。マイナスなら割り込み
    alerts: List[str] = []


class PortfolioTotal(BaseModel):
    currency: str
    cost_basis: float
    market_value: Optional[float] = None
    unrealized_pl: Optional[float] = None
    unrealized_pl_pct: Optional[float] = None
    priced_count: int
    holding_count: int


class PortfolioOut(BaseModel):
    holdings: List[HoldingOut]
    totals: List[PortfolioTotal]


# ===== ユーザー設定（マイスコア） =====

_WEIGHT = Field(default=1.0, ge=0, le=3, allow_inf_nan=False)


class LayerWeights(BaseModel):
    """レイヤーごとの重み（0 でそのレイヤーを無視）。"""

    fundamental: float = _WEIGHT
    technical: float = _WEIGHT
    qualitative: float = _WEIGHT
    income: float = _WEIGHT
    accumulation: float = _WEIGHT


class UserPreferences(BaseModel):
    default_trade_style: Optional[Literal["long_hold", "swing", "day"]] = None
    my_score_enabled: bool = False
    layer_weights: LayerWeights = Field(default_factory=LayerWeights)
    buy_threshold: float = Field(default=60.0, ge=0, le=100, allow_inf_nan=False)

    @field_validator("layer_weights")
    @classmethod
    def require_some_weight(cls, v: LayerWeights) -> LayerWeights:
        if sum(v.model_dump().values()) <= 0:
            raise ValueError("少なくとも1つのレイヤーに重みを付けてください")
        return v
