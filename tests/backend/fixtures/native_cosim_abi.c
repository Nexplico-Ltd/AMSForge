/* Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0. */
/* The installed patched header, not a Python/C redefinition, owns this test ABI. */
#include <stdbool.h>
#include <stddef.h>
#include <math.h>
#include <string.h>
#include <pthread.h>
#include <ngspice/sharedspice.h>
static SendChar *message_cb;
static ControlledExit *exit_cb;
static SendData *data_cb;
static GetVSRCData *voltage_cb;
static GetISRCData *current_cb;
static GetSyncData *sync_cb;
static void *user;
static int calls;
static bool teardown_data;
__attribute__((destructor)) static void unload(void) {
    if(message_cb){char text[]="unloaded";message_cb(text,0,user);}
}
static void emit(double voltage) {
    char node[]="OUT"; char time_name[]="time";
    vecvalues time={time_name,0.25,0,true,false};
    vecvalues value={node,voltage,0,false,false};
    pvecvalues pointers[]={&time,&value};
    vecvaluesall all={2,0,pointers};
    data_cb(&all,2,0,user);
    value.creal=777; strcpy(node,"BAD"); time.creal=999;
}
static void malformed(const char *mode) {
    vecvalues time={"time",0.25,0,true,false};vecvalues value={"OUT",0.5,0,false,false};vecvalues unused={"UNUSED",NAN,0,false,false};
    pvecvalues pointers[]={&time,&value,&unused};vecvaluesall all={3,0,pointers};
    if (!strcmp(mode,"null-data")){data_cb(NULL,0,0,user);return;}
    if (!strcmp(mode,"bad-count")){all.veccount=-1;data_cb(&all,2,0,user);return;}
    if (!strcmp(mode,"null-item")){pointers[1]=NULL;data_cb(&all,2,0,user);return;}
    if (!strcmp(mode,"missing-time")){time.is_scale=false;time.name="other";data_cb(&all,2,0,user);return;}
    if (!strcmp(mode,"negative-time")){time.creal=-1;data_cb(&all,2,0,user);return;}
    data_cb(&all,3,0,user);
}
int ngSpice_Init(SendChar *m,SendStat *status,ControlledExit *e,SendData *d,SendInitData *init,BGThreadRunning *bg,void *u) {
    (void)bg; message_cb=m;exit_cb=e;data_cb=d;user=u;calls=0;teardown_data=false;
    char text[]="initialization";message_cb(text,0,user);status(text,0,user);
    char node[]="OUT";vecinfo value={0,node,true,NULL,NULL};pvecinfo pointers[]={&value};
    vecinfoall all={"plot","title","date","tran",1,pointers};
    init(&all,0,user);strcpy(node,"BAD");return 0;
}
int ngSpice_Init_Sync(GetVSRCData *v,GetISRCData *i,GetSyncData *s,int *ident,void *u) {
    voltage_cb=v;current_cb=i;sync_cb=s;*ident=0;user=u;return 0;
}
void shim_reenter(void){emit(0.5);}
static void *thread_emit(void *unused){(void)unused;emit(0.5);return NULL;}
int ngSpice_Command(char *command) {
    if (!command)return 0;
    calls++;
    if (!strcmp(command,"null-data") || !strcmp(command,"bad-count") || !strcmp(command,"null-item") || !strcmp(command,"missing-time") || !strcmp(command,"negative-time") || !strcmp(command,"unselected-nan")){malformed(command);return 0;}
    if (!strcmp(command,"sample"))emit(0.5);
    else if (!strcmp(command,"nonfinite"))emit(NAN);
    else if (!strcmp(command,"after-error")){emit(NAN);emit(0.5);}
    else if (!strcmp(command,"thread")){pthread_t t;pthread_create(&t,NULL,thread_emit,NULL);pthread_join(t,NULL);}
    else if (!strcmp(command,"controlled"))exit_cb(5,false,false,0,user);
    else if (!strcmp(command,"command-error"))return 3;
    else if (!strcmp(command,"teardown-data"))teardown_data=true;
    else if (!strcmp(command,"source")){
        double v=0,i=0;voltage_cb(&v,0.5,"DRIVE",0,user);current_cb(&i,0.5,"SINK",0,user);
        if(v!=2.0 || i!=3.0)return 4;
    } else if (!strcmp(command,"sync")){
        double delta=0.25;sync_cb(0.5,&delta,0.125,0,0,0,user);if(delta!=0.1)return 5;
    } else if (!strcmp(command,"quit")){
        char text[]="teardown";message_cb(text,0,user);if(teardown_data)emit(0.5);
#ifndef MISSING_QUIT_ACK
        exit_cb(0,false,true,0,user);
#endif
#ifdef QUIT_STATUS_ONE
        return 1;
#endif
    }
    return 0;
}
#ifndef OMIT_CIRCUIT
int ngSpice_Circ(char **lines){return lines && lines[0]?0:1;}
#endif
NG_BOOL ngSpice_running(void){return false;}
NG_BOOL ngSpice_SetBkpt(double time){return time>0;}
NG_BOOL ngSpice_NotifyExternalDiscontinuity(void){return true;}
NG_BOOL ngSpice_ClearCrossings(void){return true;}
NG_BOOL ngSpice_AddCrossing(const char *node,double threshold,int direction,double resolution){(void)threshold;return node && direction && resolution>0;}
NG_BOOL ngSpice_ClearSourceCrossings(void){return true;}
NG_BOOL ngSpice_AddSourceCrossing(const char *node,double threshold,int direction,double resolution){(void)threshold;(void)direction;return node && resolution>0;}
int shim_calls(void){return calls;}
size_t shim_layout(size_t *out,size_t capacity) {
#define O(t,f) offsetof(t,f)
    const size_t values[]={sizeof(vecvalues),O(vecvalues,name),O(vecvalues,creal),O(vecvalues,cimag),O(vecvalues,is_scale),O(vecvalues,is_complex),
        sizeof(vecvaluesall),O(vecvaluesall,veccount),O(vecvaluesall,vecindex),O(vecvaluesall,vecsa),
        sizeof(vecinfo),O(vecinfo,number),O(vecinfo,vecname),O(vecinfo,is_real),O(vecinfo,pdvec),O(vecinfo,pdvecscale),
        sizeof(vecinfoall),O(vecinfoall,name),O(vecinfoall,title),O(vecinfoall,date),O(vecinfoall,type),O(vecinfoall,veccount),O(vecinfoall,vecs),sizeof(NG_BOOL)};
    const size_t count=sizeof(values)/sizeof(values[0]);if(capacity>=count)memcpy(out,values,sizeof(values));return count;
}
