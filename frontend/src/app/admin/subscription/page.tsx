"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  Clock,
  RefreshCw,
  QrCode,
  Sparkles,
  History,
  SlidersHorizontal,
  Ban,
  PlayCircle,
  CalendarPlus,
  XCircle,
} from "lucide-react";
import { api, APIError } from "@/lib/api";
import { isUserAuthenticated } from "@/lib/auth";
import { Navbar } from "@/components/common/Navbar";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/Card";
import { LoadingSpinner } from "@/components/common/LoadingSpinner";
import { ErrorAlert } from "@/components/common/ErrorAlert";
import type {
  RestaurantAdminInfo,
  SubscriptionHistoryItem,
  SubscriptionLifecycleStatus,
  SubscriptionStatus,
} from "@/types";

function formatDateTime(isoString?: string | null): string {
  if (!isoString) return "—";
  try {
    const d = new Date(isoString);
    return d.toLocaleDateString("en-IN", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return isoString;
  }
}

function formatDate(isoString?: string | null): string {
  if (!isoString) return "—";
  try {
    const d = new Date(isoString);
    return d.toLocaleDateString("en-IN", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return isoString;
  }
}

function toDateInputValue(isoString?: string | null): string {
  if (!isoString) return "";
  try {
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return "";
    return d.toISOString().slice(0, 10);
  } catch {
    return "";
  }
}

function startOfDayIso(dateStr: string): string {
  return `${dateStr}T00:00:00.000Z`;
}

function endOfDayIso(dateStr: string): string {
  return `${dateStr}T23:59:59.000Z`;
}

function statusBadgeClasses(status: string): string {
  switch (status) {
    case "active":
      return "bg-emerald-50 text-emerald-800 border border-emerald-200";
    case "expired":
      return "bg-amber-50 text-amber-800 border border-amber-200";
    case "cancelled":
      return "bg-red-50 text-red-800 border border-red-200";
    default:
      return "bg-slate-100 text-slate-700 border border-slate-200";
  }
}

export default function AdminSubscriptionPage() {
  const router = useRouter();
  const [subscription, setSubscription] = useState<SubscriptionStatus | null>(null);
  const [restaurant, setRestaurant] = useState<RestaurantAdminInfo | null>(null);
  const [history, setHistory] = useState<SubscriptionHistoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  // Manual form state
  const [formStatus, setFormStatus] = useState<SubscriptionLifecycleStatus>("inactive");
  const [startDate, setStartDate] = useState("");
  const [expiryDate, setExpiryDate] = useState("");
  const [paymentReference, setPaymentReference] = useState("");
  const [notes, setNotes] = useState("");

  const syncFormFromSubscription = (sub: SubscriptionStatus) => {
    const validStatuses: SubscriptionLifecycleStatus[] = ["active", "inactive", "expired", "cancelled"];
    setFormStatus(validStatuses.includes(sub.status) ? sub.status : "inactive");
    setStartDate(toDateInputValue(sub.started_at || sub.current_period_start));
    setExpiryDate(toDateInputValue(sub.expires_at));
    setPaymentReference(sub.payment_reference || "");
    setNotes(sub.notes || "");
  };

  const loadSubscriptionData = useCallback(async () => {
    try {
      setIsLoading(true);
      setError("");

      if (!isUserAuthenticated()) {
        router.push("/admin/login");
        return;
      }

      const [subData, restData, historyData] = await Promise.all([
        api.getSubscriptionStatus(),
        api.getAdminRestaurant(),
        api.getSubscriptionHistory(50),
      ]);

      setSubscription(subData);
      setRestaurant(restData);
      setHistory(historyData.records);
      syncFormFromSubscription(subData);
    } catch (err) {
      if (err instanceof APIError && err.status === 401) {
        router.push("/admin/login");
      } else if (err instanceof APIError) {
        setError(err.message);
      } else {
        setError("Failed to load subscription details. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadSubscriptionData();
  }, [loadSubscriptionData]);

  const handleAction = async (
    runner: () => Promise<{ subscription: SubscriptionStatus; message: string }>
  ) => {
    try {
      setIsSubmitting(true);
      setError("");
      setSuccessMessage("");
      const result = await runner();
      setSuccessMessage(result.message);
      await loadSubscriptionData();
    } catch (err: any) {
      setError(err?.message || "Failed to update subscription. Please verify the entered dates and try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleExtendOneMonth = () =>
    handleAction(() =>
      api.extendSubscription({
        months: 1,
        payment_reference: paymentReference.trim() || undefined,
        notes: notes.trim() || undefined,
      })
    );

  const handleActivateNow = () =>
    handleAction(() =>
      api.activateSubscription({
        months: 1,
        started_at: startDate ? startOfDayIso(startDate) : undefined,
        expires_at: expiryDate ? endOfDayIso(expiryDate) : undefined,
        payment_reference: paymentReference.trim() || undefined,
        notes: notes.trim() || undefined,
      })
    );

  const handleDeactivate = (targetStatus: "inactive" | "cancelled") =>
    handleAction(() =>
      api.deactivateSubscription({
        status: targetStatus,
        notes: notes.trim() || undefined,
      })
    );

  const handleManualSave = (e: React.FormEvent) => {
    e.preventDefault();
    handleAction(() =>
      api.updateSubscription({
        status: formStatus,
        started_at: startDate ? startOfDayIso(startDate) : undefined,
        expires_at: expiryDate ? endOfDayIso(expiryDate) : undefined,
        payment_reference: paymentReference.trim() || undefined,
        notes: notes.trim() || undefined,
      })
    );
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <Navbar restaurantName={restaurant?.name} />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
        {/* Page Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-2 border-b border-slate-200/60">
          <div>
            <div className="flex items-center space-x-2">
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                Subscription Management
              </h1>
              {subscription && (
                <span
                  className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${statusBadgeClasses(
                    subscription.status
                  )}`}
                >
                  {subscription.status.toUpperCase()}
                </span>
              )}
            </div>
            <p className="text-sm text-slate-500 mt-1">
              Manually activate, renew, extend, or pause this restaurant&apos;s monthly QR service after offline payment verification.
            </p>
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={loadSubscriptionData}
            disabled={isLoading || isSubmitting}
            className="self-start sm:self-auto flex items-center space-x-1.5 text-xs text-slate-700 bg-white hover:bg-slate-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin text-emerald-600" : "text-slate-500"}`} />
            <span>Refresh</span>
          </Button>
        </div>

        {/* Success Alert */}
        {successMessage && (
          <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 flex items-start space-x-3">
            <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
            <div>
              <p className="text-sm font-semibold">Subscription Updated</p>
              <p className="text-xs text-emerald-700 mt-0.5">{successMessage}</p>
            </div>
          </div>
        )}

        {/* Error Alert */}
        {error && (
          <ErrorAlert
            title="Subscription Error"
            message={error}
            onRetry={loadSubscriptionData}
          />
        )}

        {isLoading ? (
          <div className="py-20">
            <LoadingSpinner label="Loading subscription details..." />
          </div>
        ) : subscription ? (
          <div className="space-y-8">
            {/* Status & Plan Overview Cards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {/* Card 1: Current Plan */}
              <Card className="border-slate-200 shadow-xs">
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                      Plan
                    </span>
                    <Sparkles className="w-4 h-4 text-emerald-600" />
                  </div>
                  <CardTitle className="text-xl mt-1 text-slate-900">
                    {subscription.plan_name}
                  </CardTitle>
                  <CardDescription className="text-xs text-slate-500">
                    Manual offline payment (no online gateway)
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="flex items-baseline space-x-1">
                    <span className="text-3xl font-extrabold text-slate-900">
                      {subscription.amount_display}
                    </span>
                    <span className="text-sm font-medium text-slate-500">
                      / {subscription.billing_interval}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-slate-500">
                    Collect {subscription.amount_display} offline, verify receipt, then activate or extend access below.
                  </p>
                </CardContent>
              </Card>

              {/* Card 2: Period & Expiry */}
              <Card className="border-slate-200 shadow-xs">
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                      Billing Period
                    </span>
                    <Clock className="w-4 h-4 text-blue-600" />
                  </div>
                  <CardTitle className="text-xl mt-1 text-slate-900">
                    {subscription.status !== "active"
                      ? `Status: ${subscription.status.charAt(0).toUpperCase() + subscription.status.slice(1)}`
                      : subscription.is_expired
                      ? "Service Expired"
                      : `${subscription.remaining_days} Days Remaining`}
                  </CardTitle>
                  <CardDescription className="text-xs text-slate-500">
                    {subscription.status === "active" && !subscription.is_expired
                      ? "QR redirects are currently enabled"
                      : "QR redirects show the service-expired page"}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  <div className="flex justify-between py-1 border-b border-slate-100">
                    <span className="text-slate-500">Start Date:</span>
                    <span className="font-semibold text-slate-900">{formatDate(subscription.started_at)}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-100">
                    <span className="text-slate-500">Expiry Date:</span>
                    <span className="font-semibold text-slate-900">{formatDate(subscription.expires_at)}</span>
                  </div>
                  <div className="flex justify-between py-1">
                    <span className="text-slate-500">Last Updated By:</span>
                    <span className="text-slate-700">{subscription.updated_by || "System"}</span>
                  </div>
                </CardContent>
              </Card>

              {/* Card 3: Quick Manual Actions */}
              <Card
                className={`shadow-xs border ${
                  subscription.status !== "active" || subscription.is_expired
                    ? "border-amber-300 bg-amber-50/40"
                    : "border-slate-200 bg-white"
                }`}
              >
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                      Quick Actions
                    </span>
                    <CalendarPlus className="w-4 h-4 text-emerald-600" />
                  </div>
                  <CardTitle className="text-xl mt-1 text-slate-900">
                    {subscription.status === "active" && !subscription.is_expired
                      ? "Extend / Manage"
                      : "Activate / Renew"}
                  </CardTitle>
                  <CardDescription className="text-xs text-slate-500">
                    Instant status update after manual verification
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2.5 pt-1">
                  <Button
                    onClick={handleExtendOneMonth}
                    disabled={isSubmitting}
                    className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-medium py-2 rounded-xl flex items-center justify-center space-x-2 text-xs"
                  >
                    <CalendarPlus className="w-4 h-4" />
                    <span>
                      {subscription.status === "active" && !subscription.is_expired
                        ? "Extend +1 Month"
                        : "Renew +1 Month"}
                    </span>
                  </Button>
                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={isSubmitting}
                      onClick={() => handleDeactivate("inactive")}
                      className="text-xs text-slate-700 bg-white flex items-center justify-center space-x-1"
                    >
                      <Ban className="w-3.5 h-3.5" />
                      <span>Deactivate</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={isSubmitting}
                      onClick={() => handleDeactivate("cancelled")}
                      className="text-xs text-red-700 border-red-200 hover:bg-red-50 bg-white flex items-center justify-center space-x-1"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      <span>Cancel</span>
                    </Button>
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Manual Subscription Editor Form */}
            <Card className="border-slate-200 shadow-xs">
              <CardHeader className="pb-3">
                <div className="flex items-center space-x-2">
                  <SlidersHorizontal className="w-5 h-5 text-emerald-600" />
                  <CardTitle>Manual Subscription Controls</CardTitle>
                </div>
                <CardDescription className="text-xs text-slate-500">
                  Set an exact start date, expiry date, status, offline receipt reference, or operator notes.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleManualSave} className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <div>
                      <label htmlFor="sub-status" className="block text-xs font-medium text-slate-700 mb-1">
                        Status
                      </label>
                      <select
                        id="sub-status"
                        value={formStatus}
                        onChange={(e) => setFormStatus(e.target.value as SubscriptionLifecycleStatus)}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      >
                        <option value="active">Active</option>
                        <option value="inactive">Inactive</option>
                        <option value="expired">Expired</option>
                        <option value="cancelled">Cancelled</option>
                      </select>
                    </div>

                    <div>
                      <label htmlFor="sub-start" className="block text-xs font-medium text-slate-700 mb-1">
                        Start Date
                      </label>
                      <input
                        id="sub-start"
                        type="date"
                        value={startDate}
                        onChange={(e) => setStartDate(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      />
                    </div>

                    <div>
                      <label htmlFor="sub-expiry" className="block text-xs font-medium text-slate-700 mb-1">
                        Expiry Date
                      </label>
                      <input
                        id="sub-expiry"
                        type="date"
                        value={expiryDate}
                        onChange={(e) => setExpiryDate(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label htmlFor="sub-ref" className="block text-xs font-medium text-slate-700 mb-1">
                        Manual Payment Reference (Optional)
                      </label>
                      <input
                        id="sub-ref"
                        type="text"
                        maxLength={120}
                        placeholder="e.g. UPI ref, cash receipt #, bank transfer ID"
                        value={paymentReference}
                        onChange={(e) => setPaymentReference(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      />
                    </div>

                    <div>
                      <label htmlFor="sub-notes" className="block text-xs font-medium text-slate-700 mb-1">
                        Notes (Optional)
                      </label>
                      <input
                        id="sub-notes"
                        type="text"
                        maxLength={500}
                        placeholder="e.g. Paid ₹249 cash on 1st of month"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-3 pt-1">
                    <Button
                      type="submit"
                      disabled={isSubmitting}
                      className="bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium px-4 py-2 rounded-lg"
                    >
                      {isSubmitting ? "Saving..." : "Save Manual Changes"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={isSubmitting}
                      onClick={handleActivateNow}
                      className="text-xs text-emerald-700 border-emerald-200 hover:bg-emerald-50 bg-white flex items-center space-x-1.5"
                    >
                      <PlayCircle className="w-3.5 h-3.5" />
                      <span>Activate Using Dates</span>
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>

            {/* Permanent QR Guarantee Notice */}
            <div className="p-5 rounded-2xl bg-white border border-slate-200/90 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-start space-x-3.5">
                <div className="w-10 h-10 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700 shrink-0">
                  <QrCode className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    Permanent Table QR Code Guarantee
                  </h3>
                  <p className="text-xs text-slate-600 mt-0.5 leading-relaxed">
                    Your printed table QR codes are permanent. Activating, pausing, or renewing the subscription never changes the QR URL or requires reprinting.
                  </p>
                </div>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => router.push("/admin/qr")}
                className="shrink-0 text-xs text-slate-700"
              >
                View Table QR
              </Button>
            </div>

            {/* Subscription History Audit Table */}
            <Card className="border-slate-200 shadow-xs">
              <CardHeader className="pb-3">
                <div className="flex items-center space-x-2">
                  <History className="w-5 h-5 text-emerald-600" />
                  <CardTitle>Subscription History</CardTitle>
                </div>
                <CardDescription className="text-xs text-slate-500">
                  Immutable audit trail of every manual subscription activation, renewal, extension, and status change.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {history.length === 0 ? (
                  <div className="py-8 text-center text-slate-400 text-xs">
                    No subscription history recorded yet.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs text-slate-600">
                      <thead className="border-b border-slate-100 bg-slate-50/70 uppercase tracking-wider text-[11px] font-semibold text-slate-500">
                        <tr>
                          <th className="px-4 py-3 rounded-l-lg">Recorded</th>
                          <th className="px-4 py-3">Action</th>
                          <th className="px-4 py-3">Status</th>
                          <th className="px-4 py-3">Period</th>
                          <th className="px-4 py-3">Reference / Notes</th>
                          <th className="px-4 py-3 text-right rounded-r-lg">Updated By</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {history.map((item, idx) => (
                          <tr
                            key={item.id || `${item.created_at}-${idx}`}
                            className="hover:bg-slate-50/50 transition-colors"
                          >
                            <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">
                              {formatDateTime(item.created_at)}
                            </td>
                            <td className="px-4 py-3 capitalize text-slate-700 whitespace-nowrap">
                              {item.action || "—"}
                            </td>
                            <td className="px-4 py-3 whitespace-nowrap">
                              <span
                                className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold ${statusBadgeClasses(
                                  item.status
                                )}`}
                              >
                                {item.status.toUpperCase()}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-slate-700 whitespace-nowrap">
                              {formatDate(item.started_at || item.current_period_start)} &rarr; {formatDate(item.expires_at)}
                            </td>
                            <td className="px-4 py-3 text-slate-500 max-w-xs truncate">
                              {[item.payment_reference, item.notes].filter(Boolean).join(" — ") || "—"}
                            </td>
                            <td className="px-4 py-3 text-right text-slate-700 whitespace-nowrap">
                              {item.updated_by || "system"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        ) : null}
      </main>
    </div>
  );
}
